package com.calldetails.app;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * The tracking switch. While it is on, every call (attempt or connected) is
 * marked as tracked and synced on its own, and its recording is uploaded. When
 * it is off nothing is tracked, synced or recorded.
 *
 * Each on/off period is kept as a window, so a call only counts when it started
 * while the switch was on - switching on later never sweeps up older calls.
 */
final class Tracking {

    private static final String PREFS = "tracking_prefs";
    private static final String K_WINDOWS = "windows";
    private static final String K_SENT = "sent_keys";
    private static final String K_REC = "rec_done";
    private static final String K_STATUS = "status";
    private static final long KEEP_MS = 8L * 24L * 3600L * 1000L;
    private static final int MAX_KEYS = 3000;

    private Tracking() {
    }

    private static SharedPreferences p(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /** start,end pairs; end is 0 while the window is still open. */
    static List<long[]> windows(Context ctx) {
        List<long[]> out = new ArrayList<long[]>();
        String raw = p(ctx).getString(K_WINDOWS, "");
        if (raw.isEmpty()) {
            return out;
        }
        String[] parts = raw.split(";");
        for (int i = 0; i < parts.length; i++) {
            String[] se = parts[i].split("-");
            if (se.length != 2) {
                continue;
            }
            try {
                out.add(new long[]{Long.parseLong(se[0]), Long.parseLong(se[1])});
            } catch (NumberFormatException ignored) {
                // skip a damaged entry
            }
        }
        return out;
    }

    private static void saveWindows(Context ctx, List<long[]> list) {
        long cutoff = System.currentTimeMillis() - KEEP_MS;
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < list.size(); i++) {
            long[] w = list.get(i);
            if (w[1] != 0 && w[1] < cutoff) {
                continue;
            }
            if (sb.length() > 0) {
                sb.append(';');
            }
            sb.append(w[0]).append('-').append(w[1]);
        }
        p(ctx).edit().putString(K_WINDOWS, sb.toString()).apply();
    }

    static boolean isOn(Context ctx) {
        List<long[]> w = windows(ctx);
        return !w.isEmpty() && w.get(w.size() - 1)[1] == 0;
    }

    static void setOn(Context ctx, boolean on) {
        List<long[]> w = windows(ctx);
        long now = System.currentTimeMillis();
        boolean open = !w.isEmpty() && w.get(w.size() - 1)[1] == 0;
        if (on && !open) {
            w.add(new long[]{now, 0});
        } else if (!on && open) {
            w.get(w.size() - 1)[1] = now;
        }
        saveWindows(ctx, w);
    }

    static boolean covers(List<long[]> windows, long t) {
        for (int i = 0; i < windows.size(); i++) {
            long[] w = windows.get(i);
            if (t >= w[0] && (w[1] == 0 || t <= w[1])) {
                return true;
            }
        }
        return false;
    }

    /** The start of the oldest window still kept, or -1 when there is none. */
    static long earliest(List<long[]> windows) {
        return windows.isEmpty() ? -1 : windows.get(0)[0];
    }

    static Set<String> sentKeys(Context ctx) {
        return new HashSet<String>(p(ctx).getStringSet(K_SENT, new HashSet<String>()));
    }

    static Set<String> recDone(Context ctx) {
        return new HashSet<String>(p(ctx).getStringSet(K_REC, new HashSet<String>()));
    }

    static void saveKeys(Context ctx, Set<String> sent, Set<String> rec) {
        p(ctx).edit().putStringSet(K_SENT, trim(sent)).putStringSet(K_REC, trim(rec)).apply();
    }

    private static Set<String> trim(Set<String> s) {
        if (s.size() <= MAX_KEYS) {
            return s;
        }
        // Keys are not ordered by time, so dropping any of them is safe: the server
        // ignores a repeat and a recording already on Drive answers "already".
        Set<String> out = new HashSet<String>();
        for (String k : s) {
            if (out.size() >= MAX_KEYS / 2) {
                break;
            }
            out.add(k);
        }
        return out;
    }

    static String status(Context ctx) {
        return p(ctx).getString(K_STATUS, "");
    }

    static void setStatus(Context ctx, String text) {
        p(ctx).edit().putString(K_STATUS, text).apply();
    }
}
