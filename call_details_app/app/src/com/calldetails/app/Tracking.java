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
    // v5.5: connected calls whose recording the phone never saved (auto call recording off).
    private static final String K_NOREC = "rec_missing";
    private static final String K_REC_SETUP = "rec_setup_seen";
    private static final String K_REC_WARNED = "rec_warned_count";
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

    static Set<String> recMissing(Context ctx) {
        return new HashSet<String>(p(ctx).getStringSet(K_NOREC, new HashSet<String>()));
    }

    static void saveMissing(Context ctx, Set<String> missing) {
        p(ctx).edit().putStringSet(K_NOREC, trim(missing)).apply();
    }

    /** True once the agent has seen the "turn on auto call recording" screen. */
    static boolean recSetupSeen(Context ctx) {
        return p(ctx).getBoolean(K_REC_SETUP, false);
    }

    static void setRecSetupSeen(Context ctx) {
        p(ctx).edit().putBoolean(K_REC_SETUP, true).apply();
    }

    /** How many missing recordings the agent was last warned about, so a warning shows once. */
    static int recWarned(Context ctx) {
        return p(ctx).getInt(K_REC_WARNED, 0);
    }

    static void setRecWarned(Context ctx, int n) {
        p(ctx).edit().putInt(K_REC_WARNED, n).apply();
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

    // ------------------------------------------- which calls count (v4.2)

    private static final String K_DIALS = "app_dials";
    private static final String K_IN = "chosen_incoming";
    private static final String K_WORK_SIM = "work_sim";
    /** An outgoing call log entry this close after a tap on Call is that call. */
    private static final long DIAL_MATCH_MS = 90L * 1000L;

    static String last10(String number) {
        String d = number == null ? "" : number.replaceAll("\\D", "");
        return d.length() > 10 ? d.substring(d.length() - 10) : d;
    }

    /** Identifies one call in the log: the other number and its start time. */
    static String callId(CallRecord r) {
        return last10(r.number) + ":" + r.dateMillis;
    }

    /** Remembers a call placed with the app's Call button. */
    static void addDial(Context ctx, String number) {
        Set<String> s = cleanOld(new HashSet<String>(p(ctx).getStringSet(K_DIALS, new HashSet<String>())));
        s.add(last10(number) + ":" + System.currentTimeMillis());
        p(ctx).edit().putStringSet(K_DIALS, s).apply();
    }

    private static final String K_DESK = "desk_dials";

    /** A call the desktop asked for: its result is filled on the desktop, not here. */
    static void addDeskDial(Context ctx, String number) {
        Set<String> s = cleanOld(new HashSet<String>(p(ctx).getStringSet(K_DESK, new HashSet<String>())));
        s.add(last10(number) + ":" + System.currentTimeMillis());
        p(ctx).edit().putStringSet(K_DESK, s).apply();
    }

    static Set<String> deskDials(Context ctx) {
        return new HashSet<String>(p(ctx).getStringSet(K_DESK, new HashSet<String>()));
    }

    static Set<String> dials(Context ctx) {
        return new HashSet<String>(p(ctx).getStringSet(K_DIALS, new HashSet<String>()));
    }

    /** True when an outgoing call was placed from the app, not the phone's own dialer. */
    static boolean dialedFromApp(Set<String> dials, CallRecord r) {
        String n = last10(r.number);
        if (n.isEmpty()) {
            return false;
        }
        for (String d : dials) {
            int i = d.lastIndexOf(':');
            if (i < 0 || !d.substring(0, i).equals(n)) {
                continue;
            }
            try {
                long t = Long.parseLong(d.substring(i + 1));
                if (r.dateMillis >= t - 10000L && r.dateMillis <= t + DIAL_MATCH_MS) {
                    return true;
                }
            } catch (NumberFormatException ignored) {
                // skip a damaged entry
            }
        }
        return false;
    }

    /** Incoming calls the agent chose to track. */
    static Set<String> chosenIncoming(Context ctx) {
        return new HashSet<String>(p(ctx).getStringSet(K_IN, new HashSet<String>()));
    }

    static void setChosenIncoming(Context ctx, Set<String> ids) {
        p(ctx).edit().putStringSet(K_IN, cleanOld(ids)).apply();
    }

    private static Set<String> cleanOld(Set<String> in) {
        long cutoff = System.currentTimeMillis() - KEEP_MS;
        Set<String> out = new HashSet<String>();
        for (String d : in) {
            int i = d.lastIndexOf(':');
            try {
                if (i > 0 && Long.parseLong(d.substring(i + 1)) >= cutoff) {
                    out.add(d);
                }
            } catch (NumberFormatException ignored) {
                // drop it
            }
        }
        return out;
    }

    /** The SIM work calls go from; incoming calls on other SIMs are never offered. */
    static String workSim(Context ctx) {
        return p(ctx).getString(K_WORK_SIM, "");
    }

    static void setWorkSim(Context ctx, String id) {
        p(ctx).edit().putString(K_WORK_SIM, id == null ? "" : id).apply();
    }

    static boolean onWorkSim(Context ctx, CallRecord r) {
        String w = workSim(ctx);
        return w.isEmpty() || r.phoneAccountId == null || r.phoneAccountId.isEmpty()
                || w.equals(r.phoneAccountId);
    }
}
