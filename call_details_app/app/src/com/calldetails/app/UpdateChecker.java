package com.calldetails.app;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;

import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;

/**
 * In-app updates without the Play Store.
 *
 * The backend publishes {server}/app/version.json next to the APK. The app reads
 * it when it opens (at most every few hours, or on demand from the profile),
 * downloads a newer APK into its own cache, checks the SHA-256 against the
 * version file, and opens Android's installer. Android itself then refuses the
 * update unless it is signed with the same key as the installed app, so a
 * tampered file cannot replace it. The agent always confirms the install: Android
 * does not let an app outside the Play Store update itself silently.
 */
public final class UpdateChecker {

    private static final String PREFS = "call_details_update";
    private static final long CHECK_EVERY_MS = 4 * 3600 * 1000L;

    public interface Progress {
        void at(int percent);
    }

    private UpdateChecker() {
    }

    public static int installedCode(Context ctx) {
        try {
            PackageInfo pi = ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0);
            return pi.versionCode;
        } catch (Throwable t) {
            return 0;
        }
    }

    public static String installedName(Context ctx) {
        try {
            return ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0).versionName;
        } catch (Throwable t) {
            return "";
        }
    }

    public static boolean due(Context ctx) {
        long last = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getLong("checked_at", 0);
        return System.currentTimeMillis() - last > CHECK_EVERY_MS;
    }

    /** The newest version on the server when it is newer than this app, else null. Off the main thread. */
    public static UpdateInfo check(Context ctx, String serverUrl) {
        ApiClient.JsonReply r = ApiClient.getJson(serverUrl + "/app/version.json?t="
                + System.currentTimeMillis(), null);
        if (!r.ok()) {
            return cached(ctx);
        }
        JSONObject o = r.body;
        UpdateInfo u = new UpdateInfo();
        u.versionCode = o.optInt("version_code", 0);
        u.versionName = o.optString("version_name", "");
        u.apkUrl = o.optString("apk_url", "");
        u.sha256 = o.optString("sha256", "").toLowerCase(java.util.Locale.US);
        u.size = o.optLong("size", 0);
        u.notes = o.optString("notes", "");
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putLong("checked_at", System.currentTimeMillis())
                .putString("info", o.toString())
                .apply();
        return u.isNewerThan(installedCode(ctx)) ? u : null;
    }

    /** What the last successful check found, so the banner survives a restart offline. */
    public static UpdateInfo cached(Context ctx) {
        String raw = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("info", "");
        if (raw.isEmpty()) {
            return null;
        }
        try {
            JSONObject o = new JSONObject(raw);
            UpdateInfo u = new UpdateInfo();
            u.versionCode = o.optInt("version_code", 0);
            u.versionName = o.optString("version_name", "");
            u.apkUrl = o.optString("apk_url", "");
            u.sha256 = o.optString("sha256", "").toLowerCase(java.util.Locale.US);
            u.size = o.optLong("size", 0);
            u.notes = o.optString("notes", "");
            return u.isNewerThan(installedCode(ctx)) ? u : null;
        } catch (Throwable t) {
            return null;
        }
    }

    /**
     * Downloads and verifies the APK. Off the main thread.
     * @return the verified file
     * @throws Exception with a message fit to show the agent
     */
    public static File download(Context ctx, String serverUrl, UpdateInfo u, Progress p) throws Exception {
        String url = u.resolvedUrl(serverUrl);
        if (url == null) {
            throw new IllegalStateException("The update address is not on your company server.");
        }
        File dir = ApkProvider.dir(ctx);
        if (!dir.exists() && !dir.mkdirs()) {
            throw new IllegalStateException("No space for the update.");
        }
        File[] old = dir.listFiles();
        if (old != null) {
            for (int i = 0; i < old.length; i++) {
                old[i].delete();
            }
        }
        File out = new File(dir, "call-details-logs-" + u.versionCode + ".apk");
        HttpURLConnection c = null;
        InputStream in = null;
        OutputStream os = null;
        try {
            c = (HttpURLConnection) new URL(url).openConnection();
            c.setConnectTimeout(20000);
            c.setReadTimeout(60000);
            c.setInstanceFollowRedirects(false);
            int status = c.getResponseCode();
            if (status != 200) {
                throw new IllegalStateException("Download failed (" + status + ").");
            }
            long total = c.getContentLength() > 0 ? c.getContentLength() : u.size;
            in = c.getInputStream();
            os = new FileOutputStream(out);
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] buf = new byte[32 * 1024];
            long done = 0;
            int n;
            int lastPct = -1;
            while ((n = in.read(buf)) > 0) {
                os.write(buf, 0, n);
                md.update(buf, 0, n);
                done += n;
                if (total > 0 && p != null) {
                    int pct = (int) Math.min(100, done * 100 / total);
                    if (pct != lastPct) {
                        lastPct = pct;
                        p.at(pct);
                    }
                }
                if (done > 50L * 1024 * 1024) {
                    throw new IllegalStateException("The update file is far too large.");
                }
            }
            os.flush();
            if (!UpdateInfo.hex(md.digest()).equals(u.sha256)) {
                out.delete();
                throw new IllegalStateException("The download was damaged. Please try again.");
            }
            return out;
        } finally {
            try {
                if (os != null) {
                    os.close();
                }
            } catch (Throwable ignored) {
                // nothing to do
            }
            try {
                if (in != null) {
                    in.close();
                }
            } catch (Throwable ignored) {
                // nothing to do
            }
            if (c != null) {
                c.disconnect();
            }
        }
    }

    /** Android 8+: has the agent allowed this app to install apps? */
    public static boolean canInstall(Context ctx) {
        return Build.VERSION.SDK_INT < 26 || ctx.getPackageManager().canRequestPackageInstalls();
    }

    public static void openInstallPermission(Activity a) {
        try {
            a.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + a.getPackageName())));
        } catch (Throwable t) {
            a.startActivity(new Intent(Settings.ACTION_SECURITY_SETTINGS));
        }
    }

    /** Opens Android's installer for a verified file. */
    public static void install(Activity a, File apk) throws Exception {
        Intent i = new Intent(Intent.ACTION_VIEW);
        if (Build.VERSION.SDK_INT >= 24) {
            i.setDataAndType(ApkProvider.uriFor(apk.getName()), ApkProvider.MIME);
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        } else {
            // Android 5 and 6 installers only read plain files, so it has to sit
            // where the installer can read it.
            File ext = a.getExternalFilesDir(null);
            if (ext == null) {
                throw new IllegalStateException("No storage available for the update.");
            }
            File copy = new File(ext, apk.getName());
            copyFile(apk, copy);
            i.setDataAndType(Uri.fromFile(copy), ApkProvider.MIME);
        }
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        a.startActivity(i);
    }

    private static void copyFile(File from, File to) throws Exception {
        InputStream in = new java.io.FileInputStream(from);
        OutputStream out = new FileOutputStream(to);
        try {
            byte[] buf = new byte[32 * 1024];
            int n;
            while ((n = in.read(buf)) > 0) {
                out.write(buf, 0, n);
            }
        } finally {
            in.close();
            out.close();
        }
    }

    static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }
}
