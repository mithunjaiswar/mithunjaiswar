package com.calldetails.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.util.Log;

/** The one notification the app ever shows: the state of the daily upload. */
public final class Notifier {

    private static final String TAG = "Notifier";
    private static final String CHANNEL = "daily_upload";
    private static final int ID = 1;

    private Notifier() {
    }

    /** Replaces whatever was showing, so reminders never pile up. */
    public static void show(Context ctx, String title, String text) {
        try {
            NotificationManager nm =
                    (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) {
                return;
            }
            Notification.Builder b;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                nm.createNotificationChannel(new NotificationChannel(CHANNEL,
                        ctx.getString(R.string.channel_upload),
                        NotificationManager.IMPORTANCE_DEFAULT));
                b = new Notification.Builder(ctx, CHANNEL);
            } else {
                b = new Notification.Builder(ctx);
            }

            Intent open = new Intent(ctx, LoginActivity.class);
            open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                flags |= PendingIntent.FLAG_IMMUTABLE;
            }

            b.setSmallIcon(R.drawable.ic_stat_upload)
                    .setContentTitle(title)
                    .setContentText(text)
                    .setStyle(new Notification.BigTextStyle().bigText(text))
                    .setAutoCancel(true)
                    .setContentIntent(PendingIntent.getActivity(ctx, 0, open, flags));
            nm.notify(ID, b.build());
        } catch (Throwable t) {
            // Notifications switched off, or refused on Android 13+. The banner
            // inside the app still says the same thing.
            Log.w(TAG, "could not show notification: " + t);
        }
    }

    public static void cancel(Context ctx) {
        try {
            NotificationManager nm =
                    (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) {
                nm.cancel(ID);
            }
        } catch (Throwable ignored) {
            // nothing useful to do
        }
    }
}
