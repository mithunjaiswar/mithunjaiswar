package com.calldetails.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.telephony.TelephonyManager;
import android.util.Log;

import org.json.JSONObject;

/**
 * "Desktop calls" (v5.4). While switched on, keeps asking the server whether the
 * agent pressed Call on the desktop page, places that call from the work SIM,
 * and reports how it went so the desktop can ask for the result.
 *
 * Asks every few seconds while the desktop page is open and once a minute
 * otherwise (the server says which).
 */
public class DeskCallService extends Service {

    private static final String TAG = "DeskCallService";
    static final String ACTION_STOP = "com.calldetails.app.DESK_STOP";
    private static final String CH_ON = "desk_on";
    private static final String CH_CALL = "desk_call";
    private static final int NOTE_ON = 7;
    private static final int NOTE_TAP = 8;
    /** Give up on a call that never started after this long. */
    private static final long NO_START_MS = 60L * 1000L;
    /** Keep looking for the finished call in the log this long after it ends. */
    private static final long LOG_WAIT_MS = 30L * 1000L;
    private static final long GIVE_UP_MS = 3L * 3600L * 1000L;

    private volatile boolean running;
    private Thread loop;
    private PowerManager.WakeLock wake;
    private long idleSince;

    /** Starts the service from a screen the agent is looking at. */
    static void start(Context ctx) {
        try {
            Intent i = new Intent(ctx, DeskCallService.class);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                ctx.startForegroundService(i);
            } else {
                ctx.startService(i);
            }
        } catch (Throwable t) {
            Log.w(TAG, "could not start: " + t);
        }
    }

    static void stop(Context ctx) {
        ctx.stopService(new Intent(ctx, DeskCallService.class));
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP.equals(intent.getAction())) {
            DeskCalls.setOn(this, false);
            DeskCalls.setStatus(this, "Switched off from the notification.");
            stopSelfNow();
            return START_NOT_STICKY;
        }
        if (!DeskCalls.isOn(this) || !Session.load(this).isSignedIn()) {
            stopSelfNow();
            return START_NOT_STICKY;
        }
        try {
            Notification n = onNote("Waiting for calls from your computer.");
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(NOTE_ON, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
            } else {
                startForeground(NOTE_ON, n);
            }
        } catch (Throwable t) {
            // Android 12+ refuses a start from the background; the app starts it
            // again the next time it is opened.
            Log.w(TAG, "startForeground refused: " + t);
            stopSelf();
            return START_NOT_STICKY;
        }
        if (loop == null) {
            running = true;
            try {
                PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
                wake = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "calldetails:desk");
                wake.setReferenceCounted(false);
                wake.acquire();
            } catch (Throwable ignored) {
                // runs without it, only slower when the screen is off
            }
            loop = new Thread(new Runnable() {
                public void run() {
                    runLoop();
                }
            }, "desk-calls");
            loop.start();
        }
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        running = false;
        if (loop != null) {
            loop.interrupt();
            loop = null;
        }
        try {
            if (wake != null && wake.isHeld()) {
                wake.release();
            }
        } catch (Throwable ignored) {
            // nothing to do
        }
        super.onDestroy();
    }

    private void stopSelfNow() {
        try {
            stopForeground(true);
        } catch (Throwable ignored) {
            // was not in the foreground
        }
        stopSelf();
    }

    private void runLoop() {
        while (running) {
            long wait;
            try {
                wait = tick();
            } catch (Throwable t) {
                Log.w(TAG, "round failed", t);
                wait = 15000;
            }
            if (wait < 0) {
                break;
            }
            try {
                Thread.sleep(wait);
            } catch (InterruptedException e) {
                break;
            }
        }
    }

    /** One round. Returns how long to wait before the next, or -1 to stop. */
    private long tick() {
        Session s = Session.load(this);
        if (!s.isSignedIn() || !DeskCalls.isOn(this)) {
            stopSelfNow();
            return -1;
        }
        String unsent = DeskCalls.unsentResult(this);
        if (!unsent.isEmpty()) {
            ApiClient.JsonReply r = ApiClient.postJson(s.serverUrl, s.token, "/api/dial", unsent);
            if (r.ok() || r.status == 404 || r.status == 400) {
                DeskCalls.setUnsentResult(this, "");
            } else if (r.status == 401) {
                return signedOut();
            } else {
                return 10000;
            }
        }
        DeskCalls.Active a = DeskCalls.active(this);
        if (a != null) {
            followCall(a);
            return 2000;
        }
        ApiClient.JsonReply r = ApiClient.getJson(s.serverUrl + "/api/dial?next=1", s.token);
        if (r.status == 401) {
            return signedOut();
        }
        if (!r.ok()) {
            DeskCalls.setStatus(this, "No connection to the server. Trying again…");
            return 15000;
        }
        boolean open = r.body.optBoolean("desktop_open", false);
        DeskCalls.setStatus(this, open ? "Connected. Desktop page is open." : "Connected. Waiting for the desktop page.");
        JSONObject req = r.body.optJSONObject("request");
        if (req != null) {
            dial(req.optLong("id"), req.optString("phone", ""), req.optString("name", ""));
            return 2000;
        }
        long ms = r.body.optLong("poll_ms", 60000);
        return Math.max(2000, Math.min(ms, 120000));
    }

    private long signedOut() {
        DeskCalls.setOn(this, false);
        DeskCalls.setStatus(this, "Signed out. Sign in again on the phone.");
        stopSelfNow();
        return -1;
    }

    private boolean allowed(String perm) {
        return Build.VERSION.SDK_INT < Build.VERSION_CODES.M
                || checkSelfPermission(perm) == PackageManager.PERMISSION_GRANTED;
    }

    private int callState() {
        try {
            TelephonyManager tm = (TelephonyManager) getSystemService(Context.TELEPHONY_SERVICE);
            return tm.getCallState();
        } catch (Throwable t) {
            return TelephonyManager.CALL_STATE_IDLE;
        }
    }

    private void dial(long id, String number, String name) {
        if (id <= 0 || number.isEmpty()) {
            return;
        }
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
            report(id, false, null, "This phone is too old for desktop calls.");
            return;
        }
        if (!allowed(android.Manifest.permission.CALL_PHONE)) {
            report(id, false, null, "The app is not allowed to make calls. Open the app and allow it.");
            return;
        }
        if (callState() != TelephonyManager.CALL_STATE_IDLE) {
            report(id, false, null, "The phone is already on a call.");
            return;
        }
        if (!Tracking.isOn(this)) {
            report(id, false, null, "Tracking is off on the phone. Switch it on in the app.");
            return;
        }
        long now = System.currentTimeMillis();
        DeskCalls.setActive(this, id, number, now);
        idleSince = 0;
        // Counted like a tap on the app's own Call button.
        Tracking.addDial(this, number);
        Tracking.addDeskDial(this, number);
        try {
            Dialer.callInBackground(this, number, Dialer.workSim(this));
            updateOn("Calling " + (name.isEmpty() ? number : name) + "…");
        } catch (Throwable t) {
            // Some phones block calls started from the background: one tap instead.
            Log.w(TAG, "background call refused: " + t);
            tapToCall(id, number, name);
        }
    }

    /** Watches the call the desktop asked for until it ends, then reports it. */
    private void followCall(DeskCalls.Active a) {
        long now = System.currentTimeMillis();
        if (now - a.at > GIVE_UP_MS) {
            finish(a, false, null, "Lost track of the call.");
            return;
        }
        int st = callState();
        if (st != TelephonyManager.CALL_STATE_IDLE) {
            idleSince = 0;
            if (st == TelephonyManager.CALL_STATE_OFFHOOK && !a.offhook) {
                DeskCalls.markOffhook(this);
            }
            return;
        }
        if (!a.offhook && now - a.at < NO_START_MS) {
            return; // not started yet (or waiting for the tap)
        }
        if (idleSince == 0) {
            idleSince = now;
        }
        CallRecord r = TrackSync.findOutgoing(this, a.number, a.at - 15000L);
        if (r != null) {
            finish(a, true, r, null);
        } else if (now - idleSince > LOG_WAIT_MS) {
            finish(a, false, null, a.offhook ? "The call is not in the phone's call log."
                    : "The call did not start on the phone.");
        }
    }

    private void finish(DeskCalls.Active a, boolean ok, CallRecord r, String message) {
        DeskCalls.clearActive(this);
        cancelTap();
        report(a.id, ok, r, message);
        updateOn("Waiting for calls from your computer.");
        // Sends the call row now so the desktop result joins it straight away.
        AutoUploadService.scheduleAfterCall(this);
    }

    private void report(long id, boolean ok, CallRecord r, String message) {
        StringBuilder b = new StringBuilder();
        b.append("{\"action\":\"result\",\"id\":").append(id).append(",\"ok\":").append(ok);
        if (r != null) {
            b.append(",\"call_key\":\"").append(CallJson.escape(TrackSync.key(r))).append('"');
            b.append(",\"connected\":").append(r.durationSec > 0);
            b.append(",\"duration_sec\":").append(r.durationSec);
        }
        if (message != null) {
            b.append(",\"message\":\"").append(CallJson.escape(message)).append('"');
        }
        b.append('}');
        Session s = Session.load(this);
        ApiClient.JsonReply rep = ApiClient.postJson(s.serverUrl, s.token, "/api/dial", b.toString());
        if (!rep.ok() && rep.status != 404 && rep.status != 400) {
            DeskCalls.setUnsentResult(this, b.toString());
        }
    }

    // ------------------------------------------------------------ notifications

    private PendingIntent openApp() {
        Intent open = new Intent(this, LoginActivity.class);
        open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        return PendingIntent.getActivity(this, 0, open, immutable(PendingIntent.FLAG_UPDATE_CURRENT));
    }

    private static int immutable(int flags) {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.M ? flags | PendingIntent.FLAG_IMMUTABLE : flags;
    }

    private Notification.Builder builder(String channel, String name, int importance) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            nm.createNotificationChannel(new NotificationChannel(channel, name, importance));
            return new Notification.Builder(this, channel);
        }
        return new Notification.Builder(this);
    }

    private Notification onNote(String text) {
        Intent stop = new Intent(this, DeskCallService.class).setAction(ACTION_STOP);
        PendingIntent ps = PendingIntent.getService(this, 1, stop, immutable(PendingIntent.FLAG_UPDATE_CURRENT));
        Notification.Builder b = builder(CH_ON, "Desktop calls", NotificationManager.IMPORTANCE_LOW)
                .setSmallIcon(R.drawable.ic_stat_upload)
                .setContentTitle("Desktop calls ON")
                .setContentText(text)
                .setOngoing(true)
                .setContentIntent(openApp());
        b.addAction(new Notification.Action.Builder(0, "Switch off", ps).build());
        return b.build();
    }

    private void updateOn(String text) {
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            nm.notify(NOTE_ON, onNote(text));
        } catch (Throwable ignored) {
            // notifications refused
        }
    }

    private void tapToCall(long id, String number, String name) {
        try {
            Intent i = new Intent(this, DeskCallActivity.class)
                    .putExtra(DeskCallActivity.EXTRA_ID, id)
                    .putExtra(DeskCallActivity.EXTRA_NUMBER, number)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            PendingIntent pi = PendingIntent.getActivity(this, 2, i,
                    immutable(PendingIntent.FLAG_UPDATE_CURRENT));
            Notification.Builder b = builder(CH_CALL, "Calls from the desktop", NotificationManager.IMPORTANCE_HIGH)
                    .setSmallIcon(R.drawable.ic_stat_upload)
                    .setContentTitle("Tap to call " + (name.isEmpty() ? number : name))
                    .setContentText(number + " — asked from your computer")
                    .setAutoCancel(true)
                    .setContentIntent(pi);
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
                b.setPriority(Notification.PRIORITY_HIGH);
            }
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            nm.notify(NOTE_TAP, b.build());
        } catch (Throwable t) {
            Log.w(TAG, "could not show tap-to-call: " + t);
        }
    }

    private void cancelTap() {
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            nm.cancel(NOTE_TAP);
        } catch (Throwable ignored) {
            // nothing to do
        }
    }
}
