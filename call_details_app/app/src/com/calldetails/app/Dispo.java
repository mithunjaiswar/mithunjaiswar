package com.calldetails.app;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Dispositions (v5.3): after a connected call placed with the app's Call button,
 * the agent must say how it went before the next call. Saved on the phone by
 * call id, then sent with the tracked calls.
 */
final class Dispo {

    static final String[] CODES = {"will_pay", "own_now", "dto", "partial", "wrong_number",
            "not_connected", "other"};
    static final String[] LABELS = {"He will pay", "Interested in Own Now", "Interested in DTO",
            "Partial Payment", "Wrong number", "Not connected", "Other"};

    private static final String PREFS = "dispo_prefs";
    private static final String K_SAVED = "saved";
    private static final String K_SENT = "sent";
    private static final String K_SINCE = "since";
    private static final long KEEP_MS = 8L * 24L * 3600L * 1000L;
    /** Older calls than this are never asked about. */
    private static final long ASK_WITHIN_MS = 24L * 3600L * 1000L;

    /** One saved answer. */
    static final class Answer {
        String callId = "";
        String code = "";
        String date = "";
        String amount = "";
        String right = "";

        String encode() {
            return callId + "\t" + code + "\t" + date + "\t" + amount + "\t" + right;
        }

        static Answer decode(String s) {
            String[] p = s.split("\t", -1);
            if (p.length < 5 || p[0].isEmpty() || p[1].isEmpty()) {
                return null;
            }
            Answer a = new Answer();
            a.callId = p[0];
            a.code = p[1];
            a.date = p[2];
            a.amount = p[3];
            a.right = p[4];
            return a;
        }

        String json(String callKey) {
            StringBuilder sb = new StringBuilder("{\"call_key\":\"").append(CallJson.escape(callKey))
                    .append("\",\"disposition\":\"").append(CallJson.escape(code)).append('"');
            if (!date.isEmpty()) {
                sb.append(",\"promise_date\":\"").append(CallJson.escape(date)).append('"');
            }
            if (!amount.isEmpty()) {
                sb.append(",\"amount\":\"").append(CallJson.escape(amount)).append('"');
            }
            if (!right.isEmpty()) {
                sb.append(",\"right_number\":\"").append(CallJson.escape(right)).append('"');
            }
            return sb.append('}').toString();
        }
    }

    private Dispo() {
    }

    private static SharedPreferences p(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /** When this version first ran: calls from before it are not asked about. */
    static long since(Context ctx) {
        long s = p(ctx).getLong(K_SINCE, 0);
        if (s == 0) {
            s = System.currentTimeMillis();
            p(ctx).edit().putLong(K_SINCE, s).apply();
        }
        return s;
    }

    static Map<String, Answer> saved(Context ctx) {
        Map<String, Answer> out = new HashMap<String, Answer>();
        for (String s : p(ctx).getStringSet(K_SAVED, new HashSet<String>())) {
            Answer a = Answer.decode(s);
            if (a != null) {
                out.put(a.callId, a);
            }
        }
        return out;
    }

    static void save(Context ctx, Answer a) {
        long cutoff = System.currentTimeMillis() - KEEP_MS;
        Set<String> keep = new HashSet<String>();
        for (Answer old : saved(ctx).values()) {
            if (!old.callId.equals(a.callId) && callTime(old.callId) >= cutoff) {
                keep.add(old.encode());
            }
        }
        keep.add(a.encode());
        Set<String> sent = sent(ctx);
        sent.remove(a.callId);
        p(ctx).edit().putStringSet(K_SAVED, keep).putStringSet(K_SENT, sent).apply();
    }

    static Set<String> sent(Context ctx) {
        return new HashSet<String>(p(ctx).getStringSet(K_SENT, new HashSet<String>()));
    }

    static void saveSent(Context ctx, Set<String> sent) {
        long cutoff = System.currentTimeMillis() - KEEP_MS;
        Set<String> keep = new HashSet<String>();
        for (String id : sent) {
            if (callTime(id) >= cutoff) {
                keep.add(id);
            }
        }
        p(ctx).edit().putStringSet(K_SENT, keep).apply();
    }

    private static long callTime(String callId) {
        int i = callId.lastIndexOf(':');
        try {
            return i < 0 ? 0 : Long.parseLong(callId.substring(i + 1));
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    /**
     * The newest connected call placed from the app, while tracking was on, that
     * still has no disposition; null when there is none.
     */
    static CallRecord pending(Context ctx, List<CallRecord> rows) {
        long from = Math.max(since(ctx), System.currentTimeMillis() - ASK_WITHIN_MS);
        List<long[]> windows = Tracking.windows(ctx);
        Set<String> dials = Tracking.dials(ctx);
        Set<String> desk = Tracking.deskDials(ctx);
        Map<String, Answer> done = saved(ctx);
        CallRecord best = null;
        for (int i = 0; i < rows.size(); i++) {
            CallRecord r = rows.get(i);
            if (r.dateMillis < from || r.durationSec <= 0
                    || !CsvCore.callCategory(r.type).equals("outgoing")
                    || !Tracking.covers(windows, r.dateMillis) || !Tracking.dialedFromApp(dials, r)
                    || done.containsKey(Tracking.callId(r))
                    || Tracking.dialedFromApp(desk, r)) {
                continue;
            }
            if (best == null || r.dateMillis > best.dateMillis) {
                best = r;
            }
        }
        return best;
    }

    static String label(String code) {
        for (int i = 0; i < CODES.length; i++) {
            if (CODES[i].equals(code)) {
                return LABELS[i];
            }
        }
        return code;
    }
}
