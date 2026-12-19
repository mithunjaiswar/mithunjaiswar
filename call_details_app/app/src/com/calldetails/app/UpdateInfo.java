package com.calldetails.app;

import java.net.URI;

/**
 * What the server says the newest app is: {server}/app/version.json. Pure Java
 * (tests/UpdateInfoTest.java); the JSON is read in UpdateChecker.
 */
public final class UpdateInfo {

    public int versionCode;
    public String versionName = "";
    /** As published: absolute https, or a path on the same server. */
    public String apkUrl = "";
    /** Lowercase hex SHA-256 of the APK. The download is refused if it differs. */
    public String sha256 = "";
    public long size;
    public String notes = "";

    public boolean isNewerThan(int installedCode) {
        return versionCode > installedCode && SimInfo_notEmpty(apkUrl) && sha256.length() == 64;
    }

    /**
     * The download address, or null when it is not safe to fetch: only https, and
     * only from the same host as the server the agent signed in to, so a bad
     * version file cannot point phones at someone else's APK.
     */
    public String resolvedUrl(String serverUrl) {
        try {
            URI server = new URI(serverUrl.endsWith("/") ? serverUrl : serverUrl + "/");
            URI u = server.resolve(apkUrl.trim());
            if (!"https".equalsIgnoreCase(u.getScheme()) || u.getHost() == null
                    || !u.getHost().equalsIgnoreCase(server.getHost())) {
                return null;
            }
            return u.toString();
        } catch (Exception e) {
            return null;
        }
    }

    public static String hex(byte[] digest) {
        StringBuilder sb = new StringBuilder(digest.length * 2);
        for (int i = 0; i < digest.length; i++) {
            int b = digest[i] & 0xff;
            sb.append(Character.forDigit(b >> 4, 16)).append(Character.forDigit(b & 0xf, 16));
        }
        return sb.toString();
    }

    private static boolean SimInfo_notEmpty(String s) {
        return s != null && s.trim().length() > 0;
    }
}
