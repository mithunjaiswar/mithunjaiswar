package com.calldetails.app;

import java.security.MessageDigest;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

/**
 * Turns call rows into the JSON the backend accepts, and works out the key that
 * makes re-uploading the same period harmless.
 *
 * JSON is built by hand rather than with org.json so this class stays free of
 * Android imports and can be unit tested on a desktop JVM - the same reason the
 * CSV writer is hand rolled.
 */
public final class CallJson {

    private final SimpleDateFormat dateFmt;
    private final SimpleDateFormat dateTimeFmt;

    public CallJson(TimeZone tz) {
        dateFmt = new SimpleDateFormat("yyyy-MM-dd", Locale.US);
        dateTimeFmt = new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US);
        dateFmt.setTimeZone(tz);
        dateTimeFmt.setTimeZone(tz);
    }

    /**
     * Identifies one call. The same call uploaded twice produces the same key, so
     * the server can upsert instead of duplicating. Deliberately built from facts
     * the phone cannot change between uploads - not from the contact name, which
     * appears later once the number is saved.
     */
    public static String callKey(CallRecord r, String myNumber) {
        StringBuilder raw = new StringBuilder(96);
        raw.append(myNumber == null ? "" : myNumber.trim()).append('|');
        raw.append(r.number == null ? "" : r.number.trim()).append('|');
        raw.append(r.dateMillis).append('|');
        raw.append(r.durationSec).append('|');
        raw.append(r.type);
        return sha256Hex(raw.toString());
    }

    static String sha256Hex(String input) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] out = md.digest(input.getBytes("UTF-8"));
            StringBuilder sb = new StringBuilder(out.length * 2);
            for (int i = 0; i < out.length; i++) {
                int v = out[i] & 0xFF;
                if (v < 16) {
                    sb.append('0');
                }
                sb.append(Integer.toHexString(v));
            }
            return sb.toString();
        } catch (Exception e) {
            // Cannot happen on any supported platform, but never crash an upload.
            return Integer.toHexString(input.hashCode());
        }
    }

    /** RFC 8259 string escaping. */
    public static String escape(String value) {
        if (value == null) {
            return "";
        }
        StringBuilder sb = new StringBuilder(value.length() + 8);
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            switch (c) {
                case '"':
                    sb.append("\\\"");
                    break;
                case '\\':
                    sb.append("\\\\");
                    break;
                case '\n':
                    sb.append("\\n");
                    break;
                case '\r':
                    sb.append("\\r");
                    break;
                case '\t':
                    sb.append("\\t");
                    break;
                case '\b':
                    sb.append("\\b");
                    break;
                case '\f':
                    sb.append("\\f");
                    break;
                default:
                    if (c < 0x20) {
                        sb.append(String.format(Locale.US, "\\u%04x", (int) c));
                    } else {
                        sb.append(c);
                    }
            }
        }
        return sb.toString();
    }

    private static void field(StringBuilder sb, String name, String value, boolean comma) {
        sb.append('"').append(name).append("\":\"").append(escape(value)).append('"');
        if (comma) {
            sb.append(',');
        }
    }

    private static void number(StringBuilder sb, String name, long value, boolean comma) {
        sb.append('"').append(name).append("\":").append(value);
        if (comma) {
            sb.append(',');
        }
    }

    public String row(CallRecord r, Profile p) {
        Date d = new Date(r.dateMillis);
        String myNumber = r.myNumber == null ? "" : r.myNumber.trim();
        StringBuilder sb = new StringBuilder(320);
        sb.append('{');
        field(sb, "call_key", callKey(r, myNumber), true);
        field(sb, "date", dateFmt.format(d), true);
        field(sb, "datetime", dateTimeFmt.format(d), true);
        number(sb, "epoch_ms", r.dateMillis, true);
        field(sb, "my_name", p == null ? "" : p.name, true);
        field(sb, "my_number", myNumber, true);
        field(sb, "my_id", p == null ? "" : p.id, true);
        field(sb, "sim_slot", CsvCore.simSlotName(r.simSlot), true);
        field(sb, "sim_name", r.simName, true);
        field(sb, "contact_name", r.contactName, true);
        field(sb, "phone_number", r.number == null ? "" : r.number.trim(), true);
        field(sb, "call_type", CsvCore.callType(r.type, r.durationSec), true);
        field(sb, "call_category", CsvCore.callCategory(r.type), true);
        number(sb, "call_duration", r.durationSec, true);
        field(sb, "duration_hms", CsvCore.durationHms(r.durationSec), true);
        sb.append("\"tracked\":").append(r.tracked ? "true" : "false");
        sb.append('}');
        return sb.toString();
    }

    /**
     * One request body.
     *
     * @param from index of the first row to include
     * @param to   index just past the last row
     */
    public String batch(List<CallRecord> records, Profile p, String device, int from, int to) {
        StringBuilder sb = new StringBuilder(4096);
        sb.append('{');
        field(sb, "device", device == null ? "" : device, true);
        sb.append("\"rows\":[");
        for (int i = from; i < to && i < records.size(); i++) {
            if (i > from) {
                sb.append(',');
            }
            sb.append(row(records.get(i), p));
        }
        sb.append("]}");
        return sb.toString();
    }

    /** The login request body. The password is sent as typed, over HTTPS. */
    public static String loginBody(String email, String password, String device) {
        return "{\"email\":\"" + escape(email == null ? "" : email.trim())
                + "\",\"password\":\"" + escape(password == null ? "" : password)
                + "\",\"device\":\"" + escape(device == null ? "" : device) + "\"}";
    }

    /** The v4 login body: mobile number and 4 digit PIN. */
    public static String loginPhoneBody(String phone, String pin, String device) {
        return "{\"phone\":\"" + escape(phone == null ? "" : phone.trim())
                + "\",\"pin\":\"" + escape(pin == null ? "" : pin)
                + "\",\"device\":\"" + escape(device == null ? "" : device) + "\"}";
    }
}
