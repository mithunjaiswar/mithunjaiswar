package com.calldetails.watest;

import android.app.Notification;
import android.app.Person;
import android.content.Context;
import android.media.AudioManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.Parcelable;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

/**
 * Test listener: works out WhatsApp call start, end and duration from two signals.
 *
 * 1. WhatsApp's call notification. It appears when a call rings or starts and goes
 *    away when the call ends. While connected it usually shows a running timer,
 *    whose base time ("when") is when the call was answered.
 * 2. The phone's audio mode. Android switches to MODE_IN_COMMUNICATION while any
 *    internet call is connected, so that window is the talk time.
 *
 * Only call notifications are logged in detail. For message notifications only
 * the fact that one arrived is noted, never who sent it or what it says.
 */
public class WaCallListener extends NotificationListenerService {

    private static final String[] PACKAGES = {"com.whatsapp", "com.whatsapp.w4b"};

    private static final class Open {
        String pkg;
        long postedAt;
        long connectedAt;      // from the running timer, 0 if never seen
        String contact = "";
        String type = "";
        String lastText = "";
    }

    private final Map<String, Open> open = new HashMap<String, Open>();
    private final Handler handler = new Handler(Looper.getMainLooper());
    private AudioManager audio;
    private int lastMode = -99;
    private long commStart;    // when the audio went into communication mode
    private long commTotalMs;  // communication time seen while a call notification was open
    private Object modeListener;

    private final Runnable poll = new Runnable() {
        public void run() {
            checkMode();
            if (!open.isEmpty()) {
                handler.postDelayed(this, 1000);
            }
        }
    };

    @Override
    public void onListenerConnected() {
        audio = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
        Log2.raw(this, "listener connected, android " + Build.VERSION.SDK_INT + ", "
                + Build.MANUFACTURER + " " + Build.MODEL);
        if (Build.VERSION.SDK_INT >= 31 && audio != null) {
            AudioManager.OnModeChangedListener l = new AudioManager.OnModeChangedListener() {
                public void onModeChanged(int mode) {
                    handler.post(new Runnable() {
                        public void run() {
                            checkMode();
                        }
                    });
                }
            };
            audio.addOnModeChangedListener(getMainExecutor(), l);
            modeListener = l;
        }
        checkMode();
    }

    @Override
    public void onListenerDisconnected() {
        if (Build.VERSION.SDK_INT >= 31 && audio != null && modeListener != null) {
            audio.removeOnModeChangedListener((AudioManager.OnModeChangedListener) modeListener);
        }
        Log2.raw(this, "listener disconnected");
    }

    private static boolean watched(String pkg) {
        for (String p : PACKAGES) {
            if (p.equals(pkg)) {
                return true;
            }
        }
        return false;
    }

    private static String str(Bundle b, String key) {
        if (b == null) {
            return "";
        }
        CharSequence cs = b.getCharSequence(key);
        return cs == null ? "" : cs.toString();
    }

    /** A call notification: Android's call category or style, or call words in the text. */
    private static boolean isCall(Notification n, String text) {
        if (Notification.CATEGORY_CALL.equals(n.category)
                || Notification.CATEGORY_MISSED_CALL.equals(n.category)) {
            return true;
        }
        Bundle e = n.extras;
        if (e != null && (e.containsKey("android.callType") || e.containsKey("android.callPerson"))) {
            return true;
        }
        String t = text.toLowerCase(Locale.ROOT);
        return t.contains("voice call") || t.contains("video call") || t.contains("calling")
                || t.contains("ringing") || t.contains("call ") || t.endsWith("call")
                || t.contains("कॉल");
    }

    private static String typeOf(String text, Notification n) {
        String t = text.toLowerCase(Locale.ROOT);
        String media = t.contains("video") ? "video" : "voice";
        if (Notification.CATEGORY_MISSED_CALL.equals(n.category) || t.contains("missed")) {
            return "missed_" + media;
        }
        if (t.contains("incoming")) {
            return "incoming_" + media;
        }
        if (t.contains("calling") || t.contains("ringing")) {
            return "outgoing_" + media;
        }
        if (t.contains("ongoing")) {
            return "ongoing_" + media;
        }
        return "call_" + media;
    }

    /** Every field that might name the other person or time the call, for the raw log. */
    private static String describe(StatusBarNotification sbn) {
        Notification n = sbn.getNotification();
        Bundle e = n.extras;
        StringBuilder sb = new StringBuilder();
        sb.append("key=").append(sbn.getKey())
                .append(" id=").append(sbn.getId())
                .append(" tag=").append(sbn.getTag())
                .append(" category=").append(n.category)
                .append(" when=").append(Log2.ts(n.when))
                .append(" ongoing=").append((n.flags & Notification.FLAG_ONGOING_EVENT) != 0);
        if (Build.VERSION.SDK_INT >= 26) {
            sb.append(" channel=").append(n.getChannelId())
                    .append(" shortcut=").append(n.getShortcutId());
        }
        if (e != null) {
            sb.append(" title=").append(str(e, Notification.EXTRA_TITLE))
                    .append(" text=").append(str(e, Notification.EXTRA_TEXT))
                    .append(" sub=").append(str(e, Notification.EXTRA_SUB_TEXT))
                    .append(" chrono=").append(e.getBoolean(Notification.EXTRA_SHOW_CHRONOMETER))
                    .append(" template=").append(e.getString("android.template"))
                    .append(" callType=").append(e.get("android.callType"));
            if (Build.VERSION.SDK_INT >= 28) {
                Object cp = e.get("android.callPerson");
                if (cp instanceof Person) {
                    Person p = (Person) cp;
                    sb.append(" callPerson.name=").append(p.getName())
                            .append(" callPerson.uri=").append(p.getUri())
                            .append(" callPerson.key=").append(p.getKey());
                }
                java.util.ArrayList<?> people = e.getParcelableArrayList(Notification.EXTRA_PEOPLE_LIST);
                if (people != null) {
                    for (Object o : people) {
                        if (o instanceof Person) {
                            Person p = (Person) o;
                            sb.append(" person.name=").append(p.getName())
                                    .append(" person.uri=").append(p.getUri())
                                    .append(" person.key=").append(p.getKey());
                        }
                    }
                }
            }
            String[] legacy = e.getStringArray(Notification.EXTRA_PEOPLE);
            if (legacy != null) {
                for (String s : legacy) {
                    sb.append(" people=").append(s);
                }
            }
            sb.append(" keys=").append(e.keySet());
        }
        if (n.actions != null) {
            for (Notification.Action a : n.actions) {
                sb.append(" action=").append(a.title);
            }
        }
        return sb.toString();
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        if (!watched(sbn.getPackageName())) {
            return;
        }
        Notification n = sbn.getNotification();
        Bundle e = n.extras;
        String title = str(e, Notification.EXTRA_TITLE);
        String text = str(e, Notification.EXTRA_TEXT);
        if (!isCall(n, title + " " + text)) {
            Log2.raw(this, "message notification (not logged) pkg=" + sbn.getPackageName());
            return;
        }
        checkMode();
        Log2.raw(this, "POSTED mode=" + modeName(lastMode) + " " + describe(sbn));
        Open o = open.get(sbn.getKey());
        if (o == null) {
            o = new Open();
            o.pkg = sbn.getPackageName();
            o.postedAt = System.currentTimeMillis();
            open.put(sbn.getKey(), o);
            if (lastMode == AudioManager.MODE_IN_COMMUNICATION) {
                commStart = System.currentTimeMillis();
            }
        }
        if (title.length() > 0) {
            o.contact = title;
        }
        o.lastText = text;
        String ty = typeOf(text + " " + title, n);
        if (o.type.length() == 0 || !ty.startsWith("call_")) {
            // Keep the first direction seen (incoming/outgoing) unless it was unknown.
            if (o.type.length() == 0 || o.type.startsWith("call_") || o.type.startsWith("ongoing_")) {
                o.type = ty;
            }
        }
        boolean chrono = e != null && e.getBoolean(Notification.EXTRA_SHOW_CHRONOMETER);
        if (chrono && n.when > 0 && o.connectedAt == 0) {
            o.connectedAt = n.when;
        }
        handler.removeCallbacks(poll);
        handler.post(poll);
    }

    @Override
    public void onNotificationRemoved(StatusBarNotification sbn) {
        if (!watched(sbn.getPackageName())) {
            return;
        }
        Open o = open.remove(sbn.getKey());
        if (o == null) {
            return;
        }
        checkMode();
        long end = System.currentTimeMillis();
        if (commStart > 0 && open.isEmpty()) {
            commTotalMs += end - commStart;
            commStart = 0;
        }
        long start;
        String src;
        if (o.connectedAt > 0) {
            start = o.connectedAt;
            src = "timer";
        } else {
            start = o.postedAt;
            src = "notification";
        }
        long dur = Math.max(0, (end - start) / 1000);
        if (o.type.startsWith("missed")) {
            dur = 0;
        }
        long audioSec = commTotalMs / 1000;
        commTotalMs = 0;
        Log2.raw(this, "REMOVED key=" + sbn.getKey() + " duration=" + dur + "s audio=" + audioSec + "s");
        Log2.call(this, Log2.csv(Log2.ts(start)) + "," + Log2.csv(Log2.ts(end)) + "," + dur + ","
                + Log2.csv(o.contact) + "," + o.type + "," + src + "," + audioSec + "," + o.pkg);
    }

    private static String modeName(int m) {
        switch (m) {
            case AudioManager.MODE_NORMAL:
                return "normal";
            case AudioManager.MODE_RINGTONE:
                return "ringtone";
            case AudioManager.MODE_IN_CALL:
                return "sim_call";
            case AudioManager.MODE_IN_COMMUNICATION:
                return "internet_call";
            default:
                return String.valueOf(m);
        }
    }

    /** Notes audio mode changes; counts internet-call time only while a WhatsApp call is open. */
    private void checkMode() {
        if (audio == null) {
            return;
        }
        int m = audio.getMode();
        if (m == lastMode) {
            return;
        }
        long now = System.currentTimeMillis();
        if (!open.isEmpty()) {
            if (m == AudioManager.MODE_IN_COMMUNICATION && commStart == 0) {
                commStart = now;
            } else if (m != AudioManager.MODE_IN_COMMUNICATION && commStart > 0) {
                commTotalMs += now - commStart;
                commStart = 0;
            }
        }
        if (lastMode != -99) {
            Log2.raw(this, "audio mode " + modeName(lastMode) + " -> " + modeName(m)
                    + (open.isEmpty() ? " (no WhatsApp call open)" : ""));
        }
        lastMode = m;
    }
}
