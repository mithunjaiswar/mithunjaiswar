package com.calldetails.app;

/**
 * Cleans up whatever the user pastes into the server address box. Pure Java so
 * the rules can be unit tested on a desktop JVM.
 */
public final class ServerUrl {

    private ServerUrl() {
    }

    /**
     * Accepts "myapp.vercel.app", "https://myapp.vercel.app/", and even a pasted
     * endpoint such as "https://myapp.vercel.app/api/calls", and returns the bare
     * origin the client appends its paths to.
     */
    public static String normalise(String raw) {
        String u = raw == null ? "" : raw.trim();
        if (u.isEmpty()) {
            return "";
        }
        int cut = u.indexOf("/api/");
        if (cut > 0) {
            u = u.substring(0, cut);
        } else if (u.endsWith("/api")) {
            u = u.substring(0, u.length() - 4);
        }
        while (u.endsWith("/")) {
            u = u.substring(0, u.length() - 1);
        }
        if (u.isEmpty()) {
            return "";
        }
        if (!u.startsWith("http://") && !u.startsWith("https://")) {
            u = "https://" + u;
        }
        return u;
    }
}
