package com.calldetails.app;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/**
 * All CSV formatting rules live here. Deliberately free of Android imports so the
 * exact same code that produces the file on the phone can be exercised by
 * tests/CsvCoreTest.java on a desktop JVM.
 *
 * Not thread safe: the SimpleDateFormat fields are reused across rows.
 */
public final class CsvCore {

    public static final String[] HEADERS = {
            "date",
            "datetime",
            "my_name",
            "my_number",
            "my_id",
            "sim_slot",
            "sim_name",
            "contact_name",
            "phone_number",
            "call_type",
            "call_category",
            "call_duration",
            "duration_hms"
    };

    /** RFC 4180 line ending. Excel and every CSV parser accept it. */
    public static final String EOL = "\r\n";

    // Mirrors android.provider.CallLog.Calls, copied so this class stays Android free.
    public static final int TYPE_INCOMING = 1;
    public static final int TYPE_OUTGOING = 2;
    public static final int TYPE_MISSED = 3;
    public static final int TYPE_VOICEMAIL = 4;
    public static final int TYPE_REJECTED = 5;
    public static final int TYPE_BLOCKED = 6;
    public static final int TYPE_ANSWERED_EXTERNALLY = 7;

    public static final int PRESENTATION_ALLOWED = 1;
    public static final int PRESENTATION_RESTRICTED = 2;
    public static final int PRESENTATION_UNKNOWN = 3;
    public static final int PRESENTATION_PAYPHONE = 4;

    // The closed vocabulary the export is standardised on.
    public static final String CONNECTED = "connected";
    public static final String INCOMING = "incoming";
    public static final String OUTGOING = "outgoing";
    public static final String MISSED = "missed";
    public static final String REJECTED = "rejected";

    public static final String CAT_INCOMING = "incoming";
    public static final String CAT_OUTGOING = "outgoing";

    /** Fewest digits a value must contain before it counts as a real number. */
    private static final int MIN_DIGITS = 3;

    private final SimpleDateFormat dateFmt;
    private final SimpleDateFormat dateTimeFmt;

    public CsvCore(TimeZone tz) {
        dateFmt = new SimpleDateFormat("yyyy-MM-dd", Locale.US);
        dateTimeFmt = new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US);
        dateFmt.setTimeZone(tz);
        dateTimeFmt.setTimeZone(tz);
    }

    // ---------------------------------------------------------------- mapping

    /**
     * call_type. "connected" is any call that was actually answered, so it covers
     * both directions; "incoming" is a call that rang without any talk time, and
     * "outgoing" is a number that was dialled but never picked up. Everything the
     * platform reports collapses into these five values.
     */
    public static String callType(int type, long durationSec) {
        switch (type) {
            case TYPE_MISSED:
            case TYPE_VOICEMAIL:
                return MISSED;
            case TYPE_REJECTED:
            case TYPE_BLOCKED:
                return REJECTED;
            case TYPE_ANSWERED_EXTERNALLY:
                // Picked up on a paired watch or tablet: still an answered call.
                return CONNECTED;
            case TYPE_OUTGOING:
                return durationSec > 0 ? CONNECTED : OUTGOING;
            case TYPE_INCOMING:
                return durationSec > 0 ? CONNECTED : INCOMING;
            default:
                // OEM specific codes. Fall back to whether there was talk time
                // rather than inventing a label the user would not recognise.
                return durationSec > 0 ? CONNECTED : INCOMING;
        }
    }

    /** call_category. Direction only. Everything except a dialled call is inbound. */
    public static String callCategory(int type) {
        return type == TYPE_OUTGOING ? CAT_OUTGOING : CAT_INCOMING;
    }

    /**
     * sim_slot as a word rather than an index. Phones with more than two slots are
     * vanishingly rare, so anything past the second reads as blank instead of
     * inventing a third label.
     */
    public static String simSlotName(int slotIndex) {
        if (slotIndex == 0) {
            return "primary";
        }
        if (slotIndex == 1) {
            return "secondary";
        }
        return "";
    }

    /**
     * Whether a row carries a real, usable phone number. Withheld and unknown
     * callers are dropped from the export rather than exported as placeholders.
     */
    public static boolean isValidNumber(String raw, int presentation) {
        if (presentation == PRESENTATION_RESTRICTED
                || presentation == PRESENTATION_UNKNOWN
                || presentation == PRESENTATION_PAYPHONE) {
            return false;
        }
        String v = raw == null ? "" : raw.trim();
        if (v.isEmpty() || "-1".equals(v) || "-2".equals(v) || "-3".equals(v)) {
            return false;
        }
        int digits = 0;
        for (int i = 0; i < v.length(); i++) {
            if (v.charAt(i) >= '0' && v.charAt(i) <= '9') {
                digits++;
            }
        }
        return digits >= MIN_DIGITS;
    }

    /** Seconds to HH:MM:SS. Hours are not capped at 24 and negatives keep their sign. */
    public static String durationHms(long seconds) {
        boolean negative = seconds < 0;
        long s = negative ? -seconds : seconds;
        long h = s / 3600;
        long m = (s % 3600) / 60;
        long sec = s % 60;
        StringBuilder sb = new StringBuilder(10);
        if (negative) {
            sb.append('-');
        }
        if (h < 10) {
            sb.append('0');
        }
        sb.append(h).append(':');
        if (m < 10) {
            sb.append('0');
        }
        sb.append(m).append(':');
        if (sec < 10) {
            sb.append('0');
        }
        sb.append(sec);
        return sb.toString();
    }

    // ----------------------------------------------------------------- escape

    /** RFC 4180 escaping: quote when needed, double any embedded quote. */
    public static String escape(String value) {
        if (value == null || value.isEmpty()) {
            return "";
        }
        boolean needsQuotes = false;
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (c == ',' || c == '"' || c == '\n' || c == '\r') {
                needsQuotes = true;
                break;
            }
        }
        if (!needsQuotes) {
            char first = value.charAt(0);
            char last = value.charAt(value.length() - 1);
            if (first == ' ' || first == '\t' || last == ' ' || last == '\t') {
                needsQuotes = true;
            }
        }
        if (!needsQuotes) {
            return value;
        }
        StringBuilder sb = new StringBuilder(value.length() + 8);
        sb.append('"');
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (c == '"') {
                sb.append('"').append('"');
            } else {
                sb.append(c);
            }
        }
        sb.append('"');
        return sb.toString();
    }

    // -------------------------------------------------------------- rendering

    public static String headerLine() {
        StringBuilder sb = new StringBuilder(160);
        for (int i = 0; i < HEADERS.length; i++) {
            if (i > 0) {
                sb.append(',');
            }
            sb.append(HEADERS[i]);
        }
        return sb.toString();
    }

    /** @param p supplies my_name and my_id; my_number is already resolved on the row. */
    public String row(CallRecord r, Profile p) {
        Date d = new Date(r.dateMillis);
        String name = p == null ? "" : p.name;
        String id = p == null ? "" : p.id;
        StringBuilder sb = new StringBuilder(180);
        sb.append(dateFmt.format(d)).append(',');
        sb.append(dateTimeFmt.format(d)).append(',');
        sb.append(escape(name)).append(',');
        sb.append(escape(r.myNumber == null ? "" : r.myNumber.trim())).append(',');
        sb.append(escape(id)).append(',');
        sb.append(simSlotName(r.simSlot)).append(',');
        sb.append(escape(r.simName)).append(',');
        sb.append(escape(r.contactName)).append(',');
        sb.append(escape(r.number == null ? "" : r.number.trim())).append(',');
        sb.append(callType(r.type, r.durationSec)).append(',');
        sb.append(callCategory(r.type)).append(',');
        sb.append(r.durationSec).append(',');
        sb.append(durationHms(r.durationSec));
        return sb.toString();
    }

    /** Renders a whole batch. Used for the on-screen preview and by the tests. */
    public String build(Iterable<CallRecord> records, Profile p) {
        StringBuilder sb = new StringBuilder(4096);
        sb.append(headerLine()).append(EOL);
        for (CallRecord r : records) {
            sb.append(row(r, p)).append(EOL);
        }
        return sb.toString();
    }
}
