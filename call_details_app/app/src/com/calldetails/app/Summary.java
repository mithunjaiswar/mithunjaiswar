package com.calldetails.app;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TimeZone;

/** Counts shown on screen. Pure Java so the numbers can be unit tested. */
public final class Summary {

    public int total;
    public long totalDurationSec;
    public long oldestMillis;
    public long newestMillis;
    public int withMyNumber;
    /** call_type to count, always in the standard order. */
    public final Map<String, Integer> byType = new LinkedHashMap<String, Integer>();

    private static final String[] ORDER = {
            CsvCore.CONNECTED, CsvCore.INCOMING, CsvCore.OUTGOING,
            CsvCore.MISSED, CsvCore.REJECTED
    };

    public static Summary of(List<CallRecord> records) {
        Summary s = new Summary();
        if (records == null || records.isEmpty()) {
            return s;
        }
        s.total = records.size();
        s.oldestMillis = Long.MAX_VALUE;
        s.newestMillis = Long.MIN_VALUE;
        for (int i = 0; i < records.size(); i++) {
            CallRecord r = records.get(i);
            s.totalDurationSec += r.durationSec;
            if (r.dateMillis < s.oldestMillis) {
                s.oldestMillis = r.dateMillis;
            }
            if (r.dateMillis > s.newestMillis) {
                s.newestMillis = r.dateMillis;
            }
            if (SimInfo.notEmpty(r.myNumber)) {
                s.withMyNumber++;
            }
            String key = CsvCore.callType(r.type, r.durationSec);
            Integer prev = s.byType.get(key);
            s.byType.put(key, prev == null ? 1 : prev + 1);
        }
        // Re-key in the fixed order so the breakdown never jumps around.
        Map<String, Integer> ordered = new LinkedHashMap<String, Integer>();
        for (int i = 0; i < ORDER.length; i++) {
            Integer v = s.byType.get(ORDER[i]);
            if (v != null) {
                ordered.put(ORDER[i], v);
            }
        }
        s.byType.clear();
        s.byType.putAll(ordered);
        return s;
    }

    public String range(TimeZone tz) {
        if (total == 0) {
            return "";
        }
        SimpleDateFormat f = new SimpleDateFormat("dd MMM yyyy", Locale.US);
        f.setTimeZone(tz);
        String from = f.format(new Date(oldestMillis));
        String to = f.format(new Date(newestMillis));
        return from.equals(to) ? from : from + "  to  " + to;
    }

    public String breakdown() {
        if (total == 0) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        for (Map.Entry<String, Integer> e : byType.entrySet()) {
            if (sb.length() > 0) {
                sb.append("   ");
            }
            sb.append(e.getKey()).append(' ').append(e.getValue());
        }
        return sb.toString();
    }
}
