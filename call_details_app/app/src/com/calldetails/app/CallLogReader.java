package com.calldetails.app;

import android.content.ContentResolver;
import android.content.Context;
import android.database.Cursor;
import android.provider.CallLog;
import android.util.Log;

import java.util.ArrayList;
import java.util.List;

/**
 * Reads content://call_log/calls.
 *
 * The projection is deliberately null (select everything) instead of an explicit
 * column list: several OEM call log providers are missing columns that exist in
 * AOSP, and asking for a column they do not have throws. Instead every column is
 * looked up by name at runtime and treated as optional.
 */
public final class CallLogReader {

    private static final String TAG = "CallLogReader";

    private CallLogReader() {
    }

    /** How many rows were dropped for not carrying a real number. */
    public static int lastSkippedCount;

    /**
     * @param fromMillis inclusive lower bound, 0 for no bound
     * @param toMillis   exclusive upper bound, Long.MAX_VALUE for no bound
     * @param sims       active SIMs, used to tag each row with its slot and carrier
     */
    public static List<CallRecord> read(Context ctx, long fromMillis, long toMillis,
                                        List<SimInfo> sims) {
        List<CallRecord> out = new ArrayList<CallRecord>();
        int skipped = 0;
        ContentResolver cr = ctx.getContentResolver();

        StringBuilder where = new StringBuilder();
        List<String> args = new ArrayList<String>();
        if (fromMillis > 0) {
            where.append(CallLog.Calls.DATE).append(" >= ?");
            args.add(String.valueOf(fromMillis));
        }
        if (toMillis > 0 && toMillis != Long.MAX_VALUE) {
            if (where.length() > 0) {
                where.append(" AND ");
            }
            where.append(CallLog.Calls.DATE).append(" < ?");
            args.add(String.valueOf(toMillis));
        }
        String selection = where.length() == 0 ? null : where.toString();
        String[] selectionArgs = args.isEmpty() ? null : args.toArray(new String[args.size()]);

        Cursor c = null;
        try {
            c = cr.query(CallLog.Calls.CONTENT_URI, null, selection, selectionArgs,
                    CallLog.Calls.DATE + " DESC");
        } catch (SecurityException e) {
            throw new IllegalStateException("Call log permission was refused.", e);
        } catch (Throwable t) {
            throw new IllegalStateException("Could not open the call log: " + t.getMessage(), t);
        }
        if (c == null) {
            throw new IllegalStateException("The call log provider returned nothing.");
        }

        try {
            int iNumber = c.getColumnIndex(CallLog.Calls.NUMBER);
            int iDate = c.getColumnIndex(CallLog.Calls.DATE);
            int iDuration = c.getColumnIndex(CallLog.Calls.DURATION);
            int iType = c.getColumnIndex(CallLog.Calls.TYPE);
            int iName = c.getColumnIndex(CallLog.Calls.CACHED_NAME);
            int iPresentation = c.getColumnIndex(CallLog.Calls.NUMBER_PRESENTATION);
            int iAccount = c.getColumnIndex(CallLog.Calls.PHONE_ACCOUNT_ID);
            int iVia = c.getColumnIndex(CallLog.Calls.VIA_NUMBER);

            while (c.moveToNext()) {
                String number = getString(c, iNumber);
                int presentation = (int) getLong(c, iPresentation, CsvCore.PRESENTATION_ALLOWED);
                if (!CsvCore.isValidNumber(number, presentation)) {
                    // Withheld, unknown and payphone callers are left out entirely.
                    skipped++;
                    continue;
                }

                CallRecord r = new CallRecord();
                r.number = number.trim();
                r.dateMillis = getLong(c, iDate, 0L);
                r.durationSec = getLong(c, iDuration, 0L);
                r.type = (int) getLong(c, iType, 0L);
                r.contactName = getString(c, iName);
                r.presentation = presentation;
                r.phoneAccountId = getString(c, iAccount);
                r.viaNumber = getString(c, iVia);

                SimInfo sim = SimMatcher.match(sims, r.phoneAccountId);
                if (sim != null) {
                    r.simSlot = sim.slotIndex;
                    r.simName = SimInfo.notEmpty(sim.carrierName) ? sim.carrierName : sim.displayName;
                }
                out.add(r);
            }
        } catch (Throwable t) {
            Log.w(TAG, "stopped reading after " + out.size() + " rows: " + t);
            // Keep whatever was read rather than losing the whole export.
        } finally {
            try {
                c.close();
            } catch (Throwable ignored) {
                // nothing useful to do
            }
        }
        lastSkippedCount = skipped;
        return out;
    }

    private static String getString(Cursor c, int index) {
        if (index < 0) {
            return "";
        }
        try {
            if (c.isNull(index)) {
                return "";
            }
            String v = c.getString(index);
            return v == null ? "" : v;
        } catch (Throwable t) {
            return "";
        }
    }

    private static long getLong(Cursor c, int index, long fallback) {
        if (index < 0) {
            return fallback;
        }
        try {
            if (c.isNull(index)) {
                return fallback;
            }
            return c.getLong(index);
        } catch (Throwable t) {
            // A few providers store these as text.
            try {
                String s = c.getString(index);
                return s == null ? fallback : Long.parseLong(s.trim());
            } catch (Throwable t2) {
                return fallback;
            }
        }
    }
}
