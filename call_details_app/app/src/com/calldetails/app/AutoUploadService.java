package com.calldetails.app;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.net.NetworkInfo;
import android.os.Build;
import android.util.Log;

import java.util.List;
import java.util.TimeZone;

/**
 * The daily 8 pm upload.
 *
 * Two jobs, both through JobScheduler so there is still nothing to depend on and
 * both survive a reboot. The tick fires at 8 pm whatever the network is doing: it
 * queues the upload and, if the phone is offline, says so. The upload job waits
 * for a connection, so a phone that was offline at 8 sends as soon as it is back.
 *
 * Each run sends yesterday and today together. Rows are upserted on the server,
 * so re-sending is harmless, and it sweeps up calls made after the previous
 * evening's run.
 */
public class AutoUploadService extends JobService {

    private static final String TAG = "AutoUpload";
    private static final int JOB_TICK = 1;
    private static final int JOB_UPLOAD = 2;
    private static final int JOB_TRACK = 3;
    /** Right after a call: once the recording is written, and once more a bit later. */
    private static final int JOB_AFTER_CALL = 4;
    private static final int JOB_AFTER_CALL_RETRY = 5;
    /** 24 hour clock, the phone's own timezone. */
    static final int HOUR = 20;
    private static final long TICK_SLACK_MS = 15L * 60L * 1000L;

    // ------------------------------------------------------------- scheduling

    /** Safe to call on every app start: does nothing when the tick is queued. */
    public static void ensureScheduled(Context ctx) {
        try {
            JobScheduler js = (JobScheduler) ctx.getSystemService(Context.JOB_SCHEDULER_SERVICE);
            if (js == null) {
                return;
            }
            List<JobInfo> pending = js.getAllPendingJobs();
            if (pending != null) {
                for (int i = 0; i < pending.size(); i++) {
                    if (pending.get(i).getId() == JOB_TICK) {
                        return;
                    }
                }
            }
            scheduleTick(ctx);
        } catch (Throwable t) {
            Log.w(TAG, "could not schedule the daily upload: " + t);
        }
    }

    public static void cancelAll(Context ctx) {
        try {
            JobScheduler js = (JobScheduler) ctx.getSystemService(Context.JOB_SCHEDULER_SERVICE);
            if (js != null) {
                js.cancel(JOB_TICK);
                js.cancel(JOB_UPLOAD);
            }
        } catch (Throwable ignored) {
            // nothing useful to do
        }
    }

    /** Syncs tracked calls and recordings about every 15 minutes while tracking is on. */
    public static void scheduleTracking(Context ctx) {
        try {
            JobScheduler js = (JobScheduler) ctx.getSystemService(Context.JOB_SCHEDULER_SERVICE);
            if (js == null) {
                return;
            }
            List<JobInfo> pending = js.getAllPendingJobs();
            if (pending != null) {
                for (int i = 0; i < pending.size(); i++) {
                    if (pending.get(i).getId() == JOB_TRACK) {
                        return;
                    }
                }
            }
            js.schedule(new JobInfo.Builder(JOB_TRACK,
                    new ComponentName(ctx, AutoUploadService.class))
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .setPeriodic(15L * 60L * 1000L)
                    .setPersisted(true)
                    .build());
        } catch (Throwable t) {
            Log.w(TAG, "could not schedule tracking sync: " + t);
        }
    }

    public static void scheduleAfterCall(Context ctx) {
        try {
            JobScheduler js = (JobScheduler) ctx.getSystemService(Context.JOB_SCHEDULER_SERVICE);
            if (js == null) {
                return;
            }
            ComponentName me = new ComponentName(ctx, AutoUploadService.class);
            js.schedule(new JobInfo.Builder(JOB_AFTER_CALL, me)
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .setMinimumLatency(15L * 1000L)
                    .setBackoffCriteria(30L * 1000L, JobInfo.BACKOFF_POLICY_EXPONENTIAL)
                    .build());
            js.schedule(new JobInfo.Builder(JOB_AFTER_CALL_RETRY, me)
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .setMinimumLatency(2L * 60L * 1000L)
                    .build());
        } catch (Throwable t) {
            Log.w(TAG, "could not queue the after-call upload: " + t);
        }
    }

    public static void cancelTracking(Context ctx) {
        try {
            JobScheduler js = (JobScheduler) ctx.getSystemService(Context.JOB_SCHEDULER_SERVICE);
            if (js != null) {
                js.cancel(JOB_TRACK);
            }
        } catch (Throwable ignored) {
            // nothing scheduled
        }
    }

    private static void scheduleTick(Context ctx) {
        TimeZone tz = TimeZone.getDefault();
        long now = System.currentTimeMillis();
        long delay = Days.millisUntilNext(now, HOUR, tz);
        // Opened after 8 pm on a day the tick never ran (phone was off, or the
        // app had only just been installed): run it now rather than tomorrow.
        if (Days.isPast(now, HOUR, tz)
                && !Days.key(now, tz).equals(UploadState.lastTickDay(ctx))) {
            delay = 0L;
        }
        JobInfo job = new JobInfo.Builder(JOB_TICK,
                new ComponentName(ctx, AutoUploadService.class))
                .setMinimumLatency(delay)
                .setOverrideDeadline(delay + TICK_SLACK_MS)
                .setPersisted(true)
                .build();
        JobScheduler js = (JobScheduler) ctx.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        js.schedule(job);
    }

    private static void scheduleUpload(Context ctx) {
        JobInfo job = new JobInfo.Builder(JOB_UPLOAD,
                new ComponentName(ctx, AutoUploadService.class))
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setBackoffCriteria(5L * 60L * 1000L, JobInfo.BACKOFF_POLICY_EXPONENTIAL)
                .setPersisted(true)
                .build();
        JobScheduler js = (JobScheduler) ctx.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        js.schedule(job);
    }

    // -------------------------------------------------------------------- jobs

    @Override
    public boolean onStartJob(final JobParameters params) {
        if (params.getJobId() == JOB_TICK) {
            tick();
            return false;
        }
        if (params.getJobId() == JOB_TRACK || params.getJobId() == JOB_AFTER_CALL
                || params.getJobId() == JOB_AFTER_CALL_RETRY) {
            new Thread(new Runnable() {
                public void run() {
                    try {
                        TrackSync.Stats st = TrackSync.run(AutoUploadService.this);
                        if (st.unauthorised) {
                            Session.signOut(AutoUploadService.this);
                            cancelTracking(AutoUploadService.this);
                        }
                    } catch (Throwable t) {
                        Log.w(TAG, "tracking sync failed", t);
                    }
                    if (params.getJobId() == JOB_TRACK && !Tracking.isOn(AutoUploadService.this)) {
                        // Switched off: this was the last round for the old window.
                        cancelTracking(AutoUploadService.this);
                    }
                    jobFinished(params, false);
                }
            }, "track-sync").start();
            return true;
        }
        new Thread(new Runnable() {
            public void run() {
                boolean retry = false;
                try {
                    retry = upload();
                } catch (Throwable t) {
                    Log.w(TAG, "upload job failed", t);
                }
                jobFinished(params, retry);
            }
        }, "auto-upload").start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        // Lost the network part way through. Ask to be run again; whatever was
        // already sent is simply upserted a second time.
        return params.getJobId() == JOB_UPLOAD;
    }

    private void tick() {
        TimeZone tz = TimeZone.getDefault();
        long now = System.currentTimeMillis();
        try {
            UploadState.setLastTickDay(this, Days.key(now, tz));

            if (!Session.load(this).isSignedIn()) {
                return;
            }
            int pending = UploadState.pendingDaysAgo(this);
            if (!hasCallLogPermission()) {
                if (pending >= 0) {
                    Notifier.show(this, getString(R.string.notif_pending_title),
                            "Open the app and allow call log access to upload "
                                    + Days.phrase(now, pending, tz) + ".");
                }
                return;
            }
            scheduleUpload(this);
            if (pending >= 0 && !isOnline()) {
                Notifier.show(this, getString(R.string.notif_pending_title),
                        "Calls for " + Days.phrase(now, pending, tz)
                                + " will upload when the phone is back online.");
            }
        } catch (Throwable t) {
            Log.w(TAG, "tick failed", t);
        } finally {
            // Last, because re-using the job id replaces the run in progress.
            try {
                scheduleTick(this);
            } catch (Throwable t) {
                Log.w(TAG, "could not queue tomorrow's tick: " + t);
            }
        }
    }

    /** @return true when the job should be retried later. */
    private boolean upload() {
        Session session = Session.load(this);
        if (!session.isSignedIn() || !hasCallLogPermission()) {
            return false;
        }
        TimeZone tz = TimeZone.getDefault();
        long now = System.currentTimeMillis();
        // Someone who already uploaded both days themselves still gets a quiet
        // top-up for calls made since, but no notification about it.
        int pendingBefore = UploadState.pendingDaysAgo(this);
        long from = Days.dayStart(now, 1, tz);

        Uploader.Result r = Uploader.readAndSend(this, session, from, Long.MAX_VALUE, null);
        if (r.unauthorised) {
            Session.signOut(this);
            Notifier.show(this, getString(R.string.notif_pending_title),
                    "Your sign-in expired. Open the app and sign in again to upload.");
            return false;
        }
        if (!r.ok()) {
            Log.w(TAG, "upload failed after " + r.sent + " rows: " + r.error);
            if (pendingBefore >= 0) {
                Notifier.show(this, getString(R.string.notif_pending_title),
                        "Could not upload calls for " + Days.phrase(now, pendingBefore, tz)
                                + ". It will try again, or open the app to upload now.");
            }
            return true;
        }
        UploadState.markCovered(this, from, Long.MAX_VALUE);
        if (pendingBefore >= 0 && r.sent > 0) {
            Notifier.show(this, getString(R.string.notif_done_title),
                    r.sent + (r.sent == 1 ? " call" : " calls")
                            + " uploaded automatically for "
                            + (pendingBefore == 1 ? "yesterday and today" : "today") + ".");
        } else {
            Notifier.cancel(this);
        }
        return false;
    }

    private boolean hasCallLogPermission() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
            return true;
        }
        return checkSelfPermission(android.Manifest.permission.READ_CALL_LOG)
                == PackageManager.PERMISSION_GRANTED;
    }

    private boolean isOnline() {
        try {
            ConnectivityManager cm =
                    (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
            NetworkInfo n = cm == null ? null : cm.getActiveNetworkInfo();
            return n != null && n.isConnected();
        } catch (Throwable t) {
            // Assume it is, and let the upload job find out.
            return true;
        }
    }
}
