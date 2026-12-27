package com.calldetails.watest;

import android.content.Context;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.Charset;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/** Appends lines to the two files the agent shares at the end of the test. */
final class Log2 {

    static final String RAW = "wa_raw_log.txt";
    static final String CALLS = "wa_calls.csv";
    static final String CALLS_HEADER = "start_time,end_time,duration_sec,contact,type,start_source,"
            + "audio_connected_sec,package\n";

    private Log2() {
    }

    static File file(Context ctx, String name) {
        return new File(ctx.getFilesDir(), name);
    }

    static String ts(long ms) {
        if (ms <= 0) {
            return "";
        }
        return new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(new Date(ms));
    }

    static synchronized void raw(Context ctx, String line) {
        append(ctx, RAW, ts(System.currentTimeMillis()) + " | " + line + "\n");
    }

    static synchronized void call(Context ctx, String csvLine) {
        File f = file(ctx, CALLS);
        if (!f.exists()) {
            append(ctx, CALLS, CALLS_HEADER);
        }
        append(ctx, CALLS, csvLine + "\n");
    }

    static String csv(String s) {
        if (s == null) {
            return "";
        }
        String v = s.replace("\n", " ").replace("\r", " ");
        if (v.contains(",") || v.contains("\"")) {
            v = "\"" + v.replace("\"", "\"\"") + "\"";
        }
        return v;
    }

    private static void append(Context ctx, String name, String text) {
        FileOutputStream out = null;
        try {
            out = new FileOutputStream(file(ctx, name), true);
            out.write(text.getBytes(Charset.forName("UTF-8")));
        } catch (IOException ignored) {
            // A lost log line must never crash the listener.
        } finally {
            if (out != null) {
                try {
                    out.close();
                } catch (IOException ignored) {
                }
            }
        }
    }
}
