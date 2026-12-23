package com.calldetails.app;

import android.content.ContentUris;
import android.content.Context;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.provider.MediaStore;

import java.util.Locale;

/**
 * Finds the file the phone's own call recorder saved for a call.
 *
 * Android does not let ordinary apps record call audio, so the phone's built-in
 * auto call recording (Samsung, Xiaomi, Oppo, Realme, Vivo, OnePlus...) has to be
 * switched on. This only looks for audio saved around the call's time, and only
 * accepts a file that looks like a call recording (a "call" folder or name, or
 * the other person's number in the name), so other audio is never picked up.
 */
final class RecordingFinder {

    static final class Found {
        Uri uri;
        String name = "";
        long size;
        String mime = "application/octet-stream";
    }

    private RecordingFinder() {
    }

    static String permission() {
        return Build.VERSION.SDK_INT >= 33
                ? "android.permission.READ_MEDIA_AUDIO"
                : android.Manifest.permission.READ_EXTERNAL_STORAGE;
    }

    static boolean allowed(Context ctx) {
        return Build.VERSION.SDK_INT < Build.VERSION_CODES.M
                || ctx.checkSelfPermission(permission()) == PackageManager.PERMISSION_GRANTED;
    }

    static Found find(Context ctx, CallRecord r) {
        if (r.durationSec <= 0 || !allowed(ctx)) {
            return null;
        }
        long startS = r.dateMillis / 1000L;
        long endS = startS + r.durationSec;
        Uri base = MediaStore.Audio.Media.EXTERNAL_CONTENT_URI;
        boolean q = Build.VERSION.SDK_INT >= 29;
        String pathCol = q ? "relative_path" : MediaStore.MediaColumns.DATA;
        String[] proj = {MediaStore.MediaColumns._ID, MediaStore.MediaColumns.DISPLAY_NAME,
                MediaStore.MediaColumns.SIZE, MediaStore.MediaColumns.MIME_TYPE,
                MediaStore.MediaColumns.DATE_MODIFIED, MediaStore.Audio.AudioColumns.DURATION,
                pathCol};
        String sel = MediaStore.MediaColumns.DATE_MODIFIED + " >= ? AND "
                + MediaStore.MediaColumns.DATE_MODIFIED + " <= ?";
        String[] args = {String.valueOf(startS - 5), String.valueOf(endS + 600)};

        String digits = digits(r.number);
        String tail = digits.length() >= 10 ? digits.substring(digits.length() - 10) : digits;
        String contact = r.contactName == null ? "" : r.contactName.trim().toLowerCase(Locale.ROOT);

        Found best = null;
        int bestScore = 0;
        long bestGap = Long.MAX_VALUE;
        Cursor c = null;
        try {
            c = ctx.getContentResolver().query(base, proj, sel, args, null);
            while (c != null && c.moveToNext()) {
                String name = str(c.getString(1));
                long size = c.getLong(2);
                String mime = str(c.getString(3));
                long modified = c.getLong(4);
                long durMs = c.getLong(5);
                String path = str(c.getString(6));
                if (size <= 0) {
                    continue;
                }
                String hay = (path + "/" + name).toLowerCase(Locale.ROOT);
                int score = 0;
                if (hay.contains("call")) {
                    score += 3;
                }
                if (hay.contains("record")) {
                    score += 1;
                }
                if (tail.length() >= 7 && digits(name).contains(tail.substring(tail.length() - 7))) {
                    score += 5;
                }
                if (!contact.isEmpty() && name.toLowerCase(Locale.ROOT).contains(contact)) {
                    score += 3;
                }
                if (score < 3) {
                    continue; // not clearly a call recording
                }
                if (durMs > 0 && Math.abs(durMs / 1000L - r.durationSec) <= 5) {
                    score += 3;
                }
                long gap = Math.abs(modified - endS);
                if (score > bestScore || (score == bestScore && gap < bestGap)) {
                    Found f = new Found();
                    f.uri = ContentUris.withAppendedId(base, c.getLong(0));
                    f.name = name;
                    f.size = size;
                    if (!mime.isEmpty()) {
                        f.mime = mime;
                    }
                    best = f;
                    bestScore = score;
                    bestGap = gap;
                }
            }
        } catch (Throwable ignored) {
            return null;
        } finally {
            if (c != null) {
                c.close();
            }
        }
        return best;
    }

    /**
     * True when the phone has saved at least one call recording in the last
     * {@code days} days. False means the phone's auto call recording is most
     * likely off. Null when it cannot tell (no audio permission).
     */
    static Boolean phoneRecordsCalls(Context ctx, int days) {
        if (!allowed(ctx)) {
            return null;
        }
        long fromS = System.currentTimeMillis() / 1000L - days * 24L * 3600L;
        boolean q = Build.VERSION.SDK_INT >= 29;
        String pathCol = q ? "relative_path" : MediaStore.MediaColumns.DATA;
        String[] proj = {MediaStore.MediaColumns.DISPLAY_NAME, pathCol};
        Cursor c = null;
        try {
            c = ctx.getContentResolver().query(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, proj,
                    MediaStore.MediaColumns.DATE_MODIFIED + " >= ?",
                    new String[]{String.valueOf(fromS)}, null);
            while (c != null && c.moveToNext()) {
                String hay = (str(c.getString(1)) + "/" + str(c.getString(0))).toLowerCase(Locale.ROOT);
                if (hay.contains("call")) {
                    return Boolean.TRUE;
                }
            }
            return Boolean.FALSE;
        } catch (Throwable t) {
            return null;
        } finally {
            if (c != null) {
                c.close();
            }
        }
    }

    private static String digits(String s) {
        if (s == null) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < s.length(); i++) {
            if (Character.isDigit(s.charAt(i))) {
                sb.append(s.charAt(i));
            }
        }
        return sb.toString();
    }

    private static String str(String s) {
        return s == null ? "" : s;
    }
}
