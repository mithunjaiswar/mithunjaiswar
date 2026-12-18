package com.calldetails.app;

import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/**
 * The seven day window the app works in: today and the six days before it.
 * Plain Java, no Android imports, so the date arithmetic can be unit tested.
 */
public final class Days {

    /** How many days are on offer, today included. */
    public static final int WINDOW = 7;

    private Days() {
    }

    /**
     * Midnight at the start of the day that is {@code daysAgo} before the day
     * containing {@code now}. Negative values look forward, so -1 is tomorrow.
     * Goes through Calendar rather than subtracting 24 hours, which lands on the
     * wrong day across a daylight saving change.
     */
    public static long dayStart(long now, int daysAgo, TimeZone tz) {
        Calendar c = Calendar.getInstance(tz);
        c.setTimeInMillis(now);
        c.set(Calendar.HOUR_OF_DAY, 0);
        c.set(Calendar.MINUTE, 0);
        c.set(Calendar.SECOND, 0);
        c.set(Calendar.MILLISECOND, 0);
        c.add(Calendar.DAY_OF_MONTH, -daysAgo);
        return c.getTimeInMillis();
    }

    /** {@code YYYY-MM-DD} for the day containing {@code millis}. */
    public static String key(long millis, TimeZone tz) {
        SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd", Locale.US);
        f.setTimeZone(tz);
        return f.format(new Date(millis));
    }

    /** What the date dropdown shows for one day. */
    public static String label(long now, int daysAgo, TimeZone tz) {
        long start = dayStart(now, daysAgo, tz);
        if (daysAgo == 0) {
            return "Today  ·  " + format("dd MMM", start, tz);
        }
        if (daysAgo == 1) {
            return "Yesterday  ·  " + format("dd MMM", start, tz);
        }
        return format("EEE, dd MMM", start, tz);
    }

    /** One day in the From and To dropdowns, which have half the width. */
    public static String shortLabel(long now, int daysAgo, TimeZone tz) {
        String date = format("EEE, dd MMM", dayStart(now, daysAgo, tz), tz);
        return daysAgo == 0 ? date + " (today)" : date;
    }

    /** "today" / "yesterday" plus the date, for banners and notifications. */
    public static String phrase(long now, int daysAgo, TimeZone tz) {
        String date = format("EEE, dd MMM", dayStart(now, daysAgo, tz), tz);
        if (daysAgo == 0) {
            return "today (" + date + ")";
        }
        if (daysAgo == 1) {
            return "yesterday (" + date + ")";
        }
        return date;
    }

    private static String format(String pattern, long millis, TimeZone tz) {
        SimpleDateFormat f = new SimpleDateFormat(pattern, Locale.US);
        f.setTimeZone(tz);
        return f.format(new Date(millis));
    }

    /**
     * Which day to nag about: the older of the two when both are outstanding.
     *
     * @return 1 for yesterday, 0 for today, -1 when nothing is pending
     */
    public static int pendingDaysAgo(boolean yesterdayDone, boolean todayDone) {
        if (!yesterdayDone) {
            return 1;
        }
        return todayDone ? -1 : 0;
    }

    /** True once the clock has passed {@code hour}:00 on the day containing now. */
    public static boolean isPast(long now, int hour, TimeZone tz) {
        Calendar c = Calendar.getInstance(tz);
        c.setTimeInMillis(now);
        return c.get(Calendar.HOUR_OF_DAY) >= hour;
    }

    /** Milliseconds from now until the next {@code hour}:00, never zero. */
    public static long millisUntilNext(long now, int hour, TimeZone tz) {
        Calendar c = Calendar.getInstance(tz);
        c.setTimeInMillis(now);
        c.set(Calendar.HOUR_OF_DAY, hour);
        c.set(Calendar.MINUTE, 0);
        c.set(Calendar.SECOND, 0);
        c.set(Calendar.MILLISECOND, 0);
        if (c.getTimeInMillis() <= now) {
            c.add(Calendar.DAY_OF_MONTH, 1);
        }
        return c.getTimeInMillis() - now;
    }
}
