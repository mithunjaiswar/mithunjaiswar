package com.calldetails.app;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/**
 * The agent's profile as the server sees it (GET /api/me): their details as the
 * admin set them, and what was last uploaded. Kept on the phone so the profile
 * shows something straight away, even offline, and refreshed after every upload.
 */
public final class MeCache {

    private static final String PREFS = "call_details_me";

    public long lastUploadAt;
    public int todayCalls;
    public int todayConnected;
    public int weekCalls;
    public int weekConnected;
    public long fetchedAt;

    private MeCache() {
    }

    public static MeCache load(Context ctx) {
        SharedPreferences p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        MeCache m = new MeCache();
        m.lastUploadAt = p.getLong("last_upload_at", 0);
        m.todayCalls = p.getInt("today_calls", 0);
        m.todayConnected = p.getInt("today_connected", 0);
        m.weekCalls = p.getInt("week_calls", 0);
        m.weekConnected = p.getInt("week_connected", 0);
        m.fetchedAt = p.getLong("fetched_at", 0);
        // Today's numbers only mean today on the day they were fetched.
        String day = p.getString("today", "");
        if (!day.equals(Days.key(System.currentTimeMillis(), TimeZone.getDefault()))) {
            m.todayCalls = 0;
            m.todayConnected = 0;
        }
        return m;
    }

    public static void clear(Context ctx) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().clear().apply();
    }

    /**
     * Fetches /api/me, saves it, and copies any change the admin made to the
     * name, Agent ID or number into the session. Call off the main thread.
     * @return true when the server answered; unauthorised is reported via flag.
     */
    public static boolean refresh(Context ctx, Session s, boolean[] unauthorised) {
        if (s == null || !s.isSignedIn()) {
            return false;
        }
        String today = Days.key(System.currentTimeMillis(), TimeZone.getDefault());
        ApiClient.JsonReply r = ApiClient.getJson(s.serverUrl + "/api/me?today=" + today, s.token);
        if (r.status == 401 && unauthorised != null && unauthorised.length > 0) {
            unauthorised[0] = true;
        }
        if (!r.ok()) {
            return false;
        }
        JSONObject u = r.body.optJSONObject("user");
        JSONObject up = r.body.optJSONObject("uploads");
        if (u != null) {
            boolean changed = false;
            String name = u.optString("name", s.name);
            String agent = u.optString("agent_id", s.agentId);
            String phone = u.optString("phone_number", s.phoneNumber);
            if (!name.equals(s.name) || !agent.equals(s.agentId) || !phone.equals(s.phoneNumber)) {
                s.name = name;
                s.agentId = agent;
                s.phoneNumber = phone;
                changed = true;
            }
            if (changed) {
                s.save(ctx);
            }
        }
        if (up != null) {
            ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                    .putLong("last_upload_at", parseIso(up.optString("last_upload_at", "")))
                    .putInt("today_calls", up.optInt("today_calls", 0))
                    .putInt("today_connected", up.optInt("today_connected", 0))
                    .putInt("week_calls", up.optInt("week_calls", 0))
                    .putInt("week_connected", up.optInt("week_connected", 0))
                    .putString("today", today)
                    .putLong("fetched_at", System.currentTimeMillis())
                    .apply();
        }
        return true;
    }

    /** "18 Dec, 10:02 PM", or "Today, 10:02 PM". Empty when never uploaded. */
    public String lastUploadText() {
        if (lastUploadAt <= 0) {
            return "";
        }
        TimeZone tz = TimeZone.getDefault();
        boolean today = Days.key(lastUploadAt, tz).equals(Days.key(System.currentTimeMillis(), tz));
        SimpleDateFormat f = new SimpleDateFormat(today ? "h:mm a" : "d MMM, h:mm a", Locale.US);
        f.setTimeZone(tz);
        return (today ? "Today, " : "") + f.format(new Date(lastUploadAt));
    }

    static long parseIso(String iso) {
        if (iso == null || iso.length() < 19) {
            return 0;
        }
        try {
            SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US);
            f.setTimeZone(TimeZone.getTimeZone("UTC"));
            return f.parse(iso.substring(0, 19)).getTime();
        } catch (Exception e) {
            return 0;
        }
    }
}
