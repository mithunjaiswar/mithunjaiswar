package com.calldetails.app;

import android.content.Context;
import android.content.pm.PackageManager;
import android.os.Build;

import java.io.InputStream;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * Sends tracked calls and their recordings. Runs when the app comes to the
 * front and every ~15 minutes in the background while tracking is on.
 */
final class TrackSync {

    /** A recording can take a moment to be written after the call ends. */
    private static final long SETTLE_MS = 20L * 1000L;
    /** Stop looking for a recording this long after the call. */
    private static final long GIVE_UP_MS = 3L * 3600L * 1000L;
    /** v5.5: no recording this long after a connected call means auto call recording is off. */
    private static final long WARN_MS = 10L * 60L * 1000L;

    static final class Stats {
        int attempts;
        int connected;
        int sentNow;
        int recordingsNow;
        int recordingsDone;
        /** Connected tracked calls today with no recording 10+ minutes after the call. */
        int recordingsMissing;
        /** False when the phone saved no call recording at all in 7 days; null = cannot tell. */
        Boolean phoneRecords;
        String problem;
        boolean unauthorised;
    }

    private TrackSync() {
    }

    static synchronized Stats run(Context ctx) {
        Stats st = new Stats();
        List<long[]> windows = Tracking.windows(ctx);
        Session session = Session.load(ctx);
        boolean anyChosen = !Tracking.chosenIncoming(ctx).isEmpty();
        if ((windows.isEmpty() && !anyChosen) || !session.isSignedIn() || !callLogAllowed(ctx)) {
            return st;
        }
        long now = System.currentTimeMillis();
        long week = now - 7L * 24L * 3600L * 1000L;
        long from = anyChosen || windows.isEmpty() ? week : Math.max(Tracking.earliest(windows), week);

        List<CallRecord> rows;
        Profile profile = session.profile();
        try {
            List<SimInfo> sims = SimResolver.loadSims(ctx);
            if (sims.isEmpty()) {
                sims.add(new SimInfo());
            }
            rows = CallLogReader.read(ctx, from, Long.MAX_VALUE, sims);
            SimMatcher.applyProfile(rows, sims, profile, SimResolver.line1Number(ctx));
        } catch (Throwable t) {
            st.problem = t.getMessage();
            return st;
        }

        long todayStart = Days.dayStart(now, 0, java.util.TimeZone.getDefault());
        Set<String> sent = Tracking.sentKeys(ctx);
        Set<String> rec = Tracking.recDone(ctx);
        List<CallRecord> tracked = new ArrayList<CallRecord>();
        List<CallRecord> toSend = new ArrayList<CallRecord>();
        Set<String> dials = Tracking.dials(ctx);
        Set<String> chosen = Tracking.chosenIncoming(ctx);
        for (int i = 0; i < rows.size(); i++) {
            CallRecord r = rows.get(i);
            // Only calls placed with the app's Call button while tracking was on,
            // plus incoming calls the agent picked. Personal calls from the phone's
            // own dialer are never sent.
            boolean outgoing = CsvCore.callCategory(r.type).equals("outgoing");
            boolean pick = outgoing
                    ? Tracking.covers(windows, r.dateMillis) && Tracking.dialedFromApp(dials, r)
                    : chosen.contains(Tracking.callId(r));
            if (!pick) {
                continue;
            }
            r.tracked = true;
            tracked.add(r);
            if (r.dateMillis >= todayStart && CsvCore.callCategory(r.type).equals("outgoing")) {
                st.attempts++;
                if (r.durationSec > 0) {
                    st.connected++;
                }
            }
            if (!sent.contains(key(r))) {
                toSend.add(r);
            }
        }

        if (!toSend.isEmpty()) {
            Uploader.Result res = Uploader.send(session, toSend, profile, null);
            if (res.unauthorised) {
                st.unauthorised = true;
                return st;
            }
            if (res.ok()) {
                for (int i = 0; i < toSend.size(); i++) {
                    sent.add(key(toSend.get(i)));
                }
                st.sentNow = toSend.size();
            } else {
                st.problem = res.error;
            }
        }

        // Dispositions the agent picked after app calls (v5.3).
        java.util.Map<String, Dispo.Answer> answers = Dispo.saved(ctx);
        if (!answers.isEmpty()) {
            Set<String> dsent = Dispo.sent(ctx);
            for (int i = 0; i < tracked.size(); i++) {
                CallRecord r = tracked.get(i);
                Dispo.Answer a = answers.get(Tracking.callId(r));
                if (a == null || dsent.contains(a.callId) || !sent.contains(key(r))) {
                    continue;
                }
                ApiClient.JsonReply rep = ApiClient.postJson(session.serverUrl, session.token,
                        "/api/dispositions", a.json(key(r)));
                if (rep.ok()) {
                    dsent.add(a.callId);
                } else if (rep.status == 401) {
                    st.unauthorised = true;
                    break;
                } else {
                    st.problem = st.problem != null ? st.problem : "Disposition not sent yet: " + rep.message;
                    break;
                }
            }
            Dispo.saveSent(ctx, dsent);
        }

        // Recordings, only for calls the server already has.
        Set<String> missing = Tracking.recMissing(ctx);
        int missingBefore = countToday(tracked, missing, todayStart);
        if (!RecordingFinder.allowed(ctx)) {
            st.problem = st.problem != null ? st.problem : "Allow audio access to upload recordings.";
        } else {
            for (int i = 0; i < tracked.size(); i++) {
                CallRecord r = tracked.get(i);
                String k = key(r);
                long end = r.dateMillis + r.durationSec * 1000L;
                if (r.durationSec <= 0 || rec.contains(k) || !sent.contains(k)
                        || now - end < SETTLE_MS) {
                    continue;
                }
                String out = uploadRecording(ctx, session, r, k);
                if ("done".equals(out)) {
                    rec.add(k);
                    missing.remove(k);
                    st.recordingsNow++;
                } else if ("none".equals(out)) {
                    if (now - end > WARN_MS) {
                        missing.add(k); // still looked for until GIVE_UP_MS
                    }
                    if (now - end > GIVE_UP_MS) {
                        rec.add(k); // no recording was ever saved for this call
                    }
                } else if (out != null) {
                    st.problem = out;
                    break; // storage or network trouble: try again next round
                }
            }
        }
        for (int i = 0; i < tracked.size(); i++) {
            String tk = key(tracked.get(i));
            if (tracked.get(i).dateMillis >= todayStart && rec.contains(tk) && !missing.contains(tk)
                    && tracked.get(i).durationSec > 0) {
                st.recordingsDone++;
            }
        }
        Tracking.saveKeys(ctx, sent, rec);
        Tracking.saveMissing(ctx, missing);
        st.recordingsMissing = countToday(tracked, missing, todayStart);
        st.phoneRecords = RecordingFinder.phoneRecordsCalls(ctx, 7);
        if (st.recordingsMissing > missingBefore) {
            Notifier.show(ctx, "Call recording not found",
                    st.recordingsMissing + " call(s) today have no recording. Turn on Auto call"
                            + " recording in your phone's Phone app settings (Settings > Call"
                            + " recording > Record all calls).");
        }
        String when = new SimpleDateFormat("h:mm a", Locale.US).format(new Date());
        Tracking.setStatus(ctx, "Last sync " + when
                + (st.problem != null ? " — " + st.problem : ""));
        return st;
    }

    private static int countToday(List<CallRecord> tracked, Set<String> missing, long todayStart) {
        int n = 0;
        for (int i = 0; i < tracked.size(); i++) {
            CallRecord r = tracked.get(i);
            if (r.dateMillis >= todayStart && r.durationSec > 0 && missing.contains(key(r))) {
                n++;
            }
        }
        return n;
    }

    /** "done", "none" (no file found yet) or a problem to show. */
    private static String uploadRecording(Context ctx, Session s, CallRecord r, String k) {
        RecordingFinder.Found f = RecordingFinder.find(ctx, r);
        if (f == null) {
            return "none";
        }
        String startBody = "{\"action\":\"start\",\"call_key\":\"" + CallJson.escape(k)
                + "\",\"file_name\":\"" + CallJson.escape(f.name)
                + "\",\"mime\":\"" + CallJson.escape(f.mime)
                + "\",\"size\":" + f.size + "}";
        ApiClient.JsonReply start = ApiClient.postJson(s.serverUrl, s.token, "/api/recordings", startBody);
        if (start.status == 409) {
            return null; // call not on the server yet; next round
        }
        if (!start.ok()) {
            return start.status == 503 ? "Recording storage is not set up yet."
                    : "Recording upload failed: " + start.message;
        }
        if (start.body.optBoolean("already", false)) {
            return "done";
        }
        String url = start.body.optString("upload_url", "");
        if (url.isEmpty()) {
            return "Recording upload failed.";
        }
        String fileId = null;
        InputStream in = null;
        try {
            in = ctx.getContentResolver().openInputStream(f.uri);
            if (in != null) {
                fileId = ApiClient.putFile(url, in, f.size, f.mime);
            }
        } catch (Throwable ignored) {
            // reported below
        } finally {
            try {
                if (in != null) {
                    in.close();
                }
            } catch (Throwable ignored) {
                // nothing to do
            }
        }
        if (fileId == null) {
            return "Recording upload failed. Will retry.";
        }
        String doneBody = "{\"action\":\"done\",\"call_key\":\"" + CallJson.escape(k)
                + "\",\"file_id\":\"" + CallJson.escape(fileId) + "\"}";
        ApiClient.JsonReply done = ApiClient.postJson(s.serverUrl, s.token, "/api/recordings", doneBody);
        return done.ok() ? "done" : "Recording upload failed: " + done.message;
    }

    /**
     * The first outgoing call to this number placed at or after from, with the
     * local number filled in exactly as the upload does it, so key() matches the
     * row the server receives. Null when the log has no such call yet.
     */
    static CallRecord findOutgoing(Context ctx, String number, long from) {
        if (!callLogAllowed(ctx)) {
            return null;
        }
        Session session = Session.load(ctx);
        List<SimInfo> sims = SimResolver.loadSims(ctx);
        if (sims.isEmpty()) {
            sims.add(new SimInfo());
        }
        List<CallRecord> rows = CallLogReader.read(ctx, from, Long.MAX_VALUE, sims);
        SimMatcher.applyProfile(rows, sims, session.profile(), SimResolver.line1Number(ctx));
        String n = Tracking.last10(number);
        CallRecord best = null;
        for (int i = 0; i < rows.size(); i++) {
            CallRecord r = rows.get(i);
            if (r.dateMillis < from || !CsvCore.callCategory(r.type).equals("outgoing")
                    || !Tracking.last10(r.number).equals(n)) {
                continue;
            }
            if (best == null || r.dateMillis < best.dateMillis) {
                best = r;
            }
        }
        return best;
    }

    static String key(CallRecord r) {
        return CallJson.callKey(r, r.myNumber == null ? "" : r.myNumber.trim());
    }

    private static boolean callLogAllowed(Context ctx) {
        return Build.VERSION.SDK_INT < Build.VERSION_CODES.M
                || ctx.checkSelfPermission(android.Manifest.permission.READ_CALL_LOG)
                == PackageManager.PERMISSION_GRANTED;
    }
}
