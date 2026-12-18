package com.calldetails.app;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;

/** Who is signed in on this phone, and where their data goes. */
public class Session {

    private static final String PREFS = "call_details_prefs";

    public String serverUrl = "";
    public String token = "";
    public String email = "";
    public String name = "";
    public String agentId = "";
    public String phoneNumber = "";

    public static Session load(Context ctx) {
        SharedPreferences p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        Session s = new Session();
        s.serverUrl = p.getString("server_url", "");
        s.token = p.getString("auth_token", "");
        s.email = p.getString("auth_email", "");
        s.name = p.getString("auth_name", "");
        s.agentId = p.getString("auth_agent_id", "");
        s.phoneNumber = p.getString("auth_phone", "");
        return s;
    }

    public void save(Context ctx) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putString("server_url", serverUrl)
                .putString("auth_token", token)
                .putString("auth_email", email)
                .putString("auth_name", name)
                .putString("auth_agent_id", agentId)
                .putString("auth_phone", phoneNumber)
                .apply();
    }

    /** Forgets the token but keeps the server address, so signing back in is quick. */
    public static void signOut(Context ctx) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .remove("auth_token")
                .remove("auth_email")
                .remove("auth_name")
                .remove("auth_agent_id")
                .remove("auth_phone")
                .apply();
        UploadState.clear(ctx);
        MeCache.clear(ctx);
        Notifier.cancel(ctx);
    }

    /** The account is the single source of truth for who the rows belong to. */
    public Profile profile() {
        Profile p = new Profile();
        p.name = name;
        p.id = SimInfo.notEmpty(agentId) ? agentId : email;
        p.defaultNumber = phoneNumber;
        return p;
    }

    public boolean isSignedIn() {
        return SimInfo.notEmpty(token) && SimInfo.notEmpty(serverUrl);
    }

    /** Trailing slashes and a pasted /api suffix are both tolerated. */
    public static String normaliseServerUrl(String raw) {
        return ServerUrl.normalise(raw);
    }

    public static String deviceLabel() {
        String m = Build.MANUFACTURER == null ? "" : Build.MANUFACTURER;
        String d = Build.MODEL == null ? "" : Build.MODEL;
        String label = (m + " " + d).trim();
        return label.isEmpty() ? "android" : label;
    }
}
