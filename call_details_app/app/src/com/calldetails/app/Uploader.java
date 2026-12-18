package com.calldetails.app;

import android.content.Context;

import java.util.ArrayList;
import java.util.List;
import java.util.TimeZone;

/**
 * The upload itself, shared by the Upload button and the 8 pm background job so
 * both send exactly the same rows with exactly the same call keys. Everything
 * here blocks; call it off the main thread.
 */
public final class Uploader {

    private static final int BATCH = 500;

    private Uploader() {
    }

    public static class Result {
        /** Rows the server accepted. */
        public int sent;
        /** Rows there were to send. */
        public int total;
        /** True when the token is dead and the user has to sign in again. */
        public boolean unauthorised;
        /** Null when everything went through. */
        public String error;

        public boolean ok() {
            return error == null && !unauthorised;
        }
    }

    public interface Progress {
        void sent(int done, int total);
    }

    /** Sends rows in batches, so one oversized request cannot fail the lot. */
    public static Result send(Session session, List<CallRecord> rows, Profile profile,
                              Progress progress) {
        Result out = new Result();
        out.total = rows.size();
        CallJson json = new CallJson(TimeZone.getDefault());
        String device = Session.deviceLabel();

        for (int from = 0; from < rows.size(); from += BATCH) {
            int to = Math.min(from + BATCH, rows.size());
            if (progress != null) {
                progress.sent(out.sent, out.total);
            }
            String body = json.batch(rows, profile, device, from, to);
            ApiClient.UploadResult r = ApiClient.uploadBatch(session.serverUrl, session.token, body);
            if (!r.ok) {
                out.unauthorised = r.unauthorised;
                out.error = r.message;
                break;
            }
            out.sent += r.accepted;
        }
        return out;
    }

    /**
     * Reads the call log for a period, across every SIM, and uploads it.
     *
     * @param fromMillis inclusive
     * @param toMillis   exclusive, Long.MAX_VALUE for no upper bound
     */
    public static Result readAndSend(Context ctx, Session session, long fromMillis,
                                     long toMillis, Progress progress) {
        List<CallRecord> rows;
        Profile profile = session.profile();
        try {
            List<SimInfo> sims = SimResolver.loadSims(ctx);
            if (sims.isEmpty()) {
                sims.add(new SimInfo());
            }
            String line1 = SimResolver.line1Number(ctx);
            rows = CallLogReader.read(ctx, fromMillis, toMillis, sims);
            SimMatcher.applyProfile(rows, sims, profile, line1);
        } catch (Throwable t) {
            Result failed = new Result();
            failed.error = t.getMessage() == null ? t.toString() : t.getMessage();
            return failed;
        }
        if (rows.isEmpty()) {
            return new Result();
        }
        return send(session, new ArrayList<CallRecord>(rows), profile, progress);
    }
}
