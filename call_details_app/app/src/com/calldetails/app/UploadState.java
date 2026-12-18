package com.calldetails.app;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.Map;
import java.util.TimeZone;

/**
 * Remembers which days have been uploaded from this phone, so the app knows
 * whether to remind about today or yesterday. Kept apart from the session prefs
 * so signing out can wipe it in one go.
 */
public final class UploadState {

    private static final String PREFS = "call_details_uploads";
    private static final String DAY = "day_";
    private static final String LAST_TICK = "last_tick_day";

    private UploadState() {
    }

    private static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    public static boolean isDone(Context ctx, int daysAgo) {
        TimeZone tz = TimeZone.getDefault();
        long now = System.currentTimeMillis();
        return prefs(ctx).contains(DAY + Days.key(Days.dayStart(now, daysAgo, tz), tz));
    }

    /** @return 1 for yesterday, 0 for today, -1 when both are uploaded. */
    public static int pendingDaysAgo(Context ctx) {
        return Days.pendingDaysAgo(isDone(ctx, 1), isDone(ctx, 0));
    }

    /**
     * Records an upload of everything between the two instants. A day only counts
     * when the upload covered all of it so far - today is covered by anything
     * that started at or before midnight and ran up to now.
     *
     * @param fromMillis inclusive
     * @param toMillis   exclusive, Long.MAX_VALUE for "up to now"
     */
    public static void markCovered(Context ctx, long fromMillis, long toMillis) {
        TimeZone tz = TimeZone.getDefault();
        long now = System.currentTimeMillis();
        SharedPreferences p = prefs(ctx);
        SharedPreferences.Editor e = p.edit();

        // Anything older than the window can never be asked about again.
        String oldest = Days.key(Days.dayStart(now, Days.WINDOW - 1, tz), tz);
        for (Map.Entry<String, ?> entry : p.getAll().entrySet()) {
            String k = entry.getKey();
            if (k.startsWith(DAY) && k.substring(DAY.length()).compareTo(oldest) < 0) {
                e.remove(k);
            }
        }

        for (int daysAgo = 0; daysAgo < Days.WINDOW; daysAgo++) {
            long start = Days.dayStart(now, daysAgo, tz);
            long end = Math.min(Days.dayStart(now, daysAgo - 1, tz), now);
            if (fromMillis <= start && toMillis >= end) {
                e.putLong(DAY + Days.key(start, tz), now);
            }
        }
        e.apply();
    }

    /** The day the 8 pm check last ran, so a late app open can catch up once. */
    public static String lastTickDay(Context ctx) {
        return prefs(ctx).getString(LAST_TICK, "");
    }

    public static void setLastTickDay(Context ctx, String dayKey) {
        prefs(ctx).edit().putString(LAST_TICK, dayKey).apply();
    }

    /** A different person may sign in next; their days start out unuploaded. */
    public static void clear(Context ctx) {
        prefs(ctx).edit().clear().apply();
    }
}
