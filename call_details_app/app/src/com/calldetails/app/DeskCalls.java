package com.calldetails.app;

import android.content.Context;
import android.content.SharedPreferences;

/**
 * State of "Desktop calls" (v5.4): the switch, and the one call the desktop
 * asked for that this phone is placing right now.
 */
final class DeskCalls {

    private static final String PREFS = "desk_prefs";
    private static final String K_ON = "on";
    private static final String K_ID = "active_id";
    private static final String K_NUM = "active_number";
    private static final String K_AT = "active_at";
    private static final String K_OFFHOOK = "active_offhook";
    private static final String K_RESULT = "unsent_result";
    private static final String K_STATUS = "status";

    private DeskCalls() {
    }

    private static SharedPreferences p(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static boolean isOn(Context ctx) {
        return p(ctx).getBoolean(K_ON, false);
    }

    static void setOn(Context ctx, boolean on) {
        p(ctx).edit().putBoolean(K_ON, on).apply();
    }

    static final class Active {
        long id;
        String number;
        long at;
        boolean offhook;
    }

    /** The call being placed for the desktop, or null. */
    static Active active(Context ctx) {
        SharedPreferences s = p(ctx);
        long id = s.getLong(K_ID, 0);
        if (id <= 0) {
            return null;
        }
        Active a = new Active();
        a.id = id;
        a.number = s.getString(K_NUM, "");
        a.at = s.getLong(K_AT, 0);
        a.offhook = s.getBoolean(K_OFFHOOK, false);
        return a;
    }

    static void setActive(Context ctx, long id, String number, long at) {
        p(ctx).edit().putLong(K_ID, id).putString(K_NUM, number).putLong(K_AT, at)
                .putBoolean(K_OFFHOOK, false).apply();
    }

    static void markOffhook(Context ctx) {
        p(ctx).edit().putBoolean(K_OFFHOOK, true).apply();
    }

    static void clearActive(Context ctx) {
        p(ctx).edit().remove(K_ID).remove(K_NUM).remove(K_AT).remove(K_OFFHOOK).apply();
    }

    /** A result the server has not accepted yet (JSON body), sent again on the next round. */
    static String unsentResult(Context ctx) {
        return p(ctx).getString(K_RESULT, "");
    }

    static void setUnsentResult(Context ctx, String body) {
        p(ctx).edit().putString(K_RESULT, body == null ? "" : body).apply();
    }

    static String status(Context ctx) {
        return p(ctx).getString(K_STATUS, "");
    }

    static void setStatus(Context ctx, String text) {
        p(ctx).edit().putString(K_STATUS, text).apply();
    }
}
