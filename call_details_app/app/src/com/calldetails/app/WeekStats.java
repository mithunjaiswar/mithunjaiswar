package com.calldetails.app;

import java.util.ArrayList;
import java.util.List;
import java.util.TimeZone;

/**
 * The 7 day performance view: per day and in total, how many calls, how many
 * connected, how many hung up. Pure Java so tests/WeekStatsTest.java can run it
 * on a desktop JVM.
 *
 * Definitions, kept in one place so the screen and the Google Sheet agree:
 *   total      every call in the log that day, both directions
 *   connected  any call with talk time (CsvCore "connected")
 *   hang-up    every call without talk time: dialled but not answered, missed,
 *              rejected, or rang without being picked up. total = connected + hang-up
 *   dialled    calls the agent made (outgoing direction), connected or not
 */
public final class WeekStats {

    public static final class Day {
        public final int daysAgo;
        public final long startMillis;
        public int total;
        public int connected;
        public int hangup;
        public int dialled;
        public int notAnswered;
        public int missed;
        public int rejected;
        public long talkSec;

        Day(int daysAgo, long startMillis) {
            this.daysAgo = daysAgo;
            this.startMillis = startMillis;
        }

        /** 0 to 100, rounded; 0 when there were no calls. */
        public int connectRate() {
            return total == 0 ? 0 : Math.round(connected * 100f / total);
        }

        void add(CallRecord r) {
            String type = CsvCore.callType(r.type, r.durationSec);
            total++;
            if (CsvCore.CONNECTED.equals(type)) {
                connected++;
                talkSec += Math.max(0, r.durationSec);
            } else {
                hangup++;
                if (CsvCore.OUTGOING.equals(type)) {
                    notAnswered++;
                } else if (CsvCore.MISSED.equals(type)) {
                    missed++;
                } else if (CsvCore.REJECTED.equals(type)) {
                    rejected++;
                }
            }
            if (CsvCore.CAT_OUTGOING.equals(CsvCore.callCategory(r.type))) {
                dialled++;
            }
        }
    }

    /** Newest first: index 0 is today. */
    public final List<Day> days = new ArrayList<Day>();
    public final Day all = new Day(-1, 0);

    public static WeekStats of(List<CallRecord> records, long now, TimeZone tz) {
        WeekStats w = new WeekStats();
        for (int i = 0; i < Days.WINDOW; i++) {
            w.days.add(new Day(i, Days.dayStart(now, i, tz)));
        }
        if (records == null) {
            return w;
        }
        long oldest = w.days.get(Days.WINDOW - 1).startMillis;
        for (int i = 0; i < records.size(); i++) {
            CallRecord r = records.get(i);
            if (r.dateMillis < oldest || r.dateMillis > now) {
                continue;
            }
            for (int d = 0; d < w.days.size(); d++) {
                if (r.dateMillis >= w.days.get(d).startMillis) {
                    w.days.get(d).add(r);
                    w.all.add(r);
                    break;
                }
            }
        }
        return w;
    }

    /** The busiest day's total, for scaling the bars. At least 1. */
    public int maxTotal() {
        int m = 1;
        for (int i = 0; i < days.size(); i++) {
            m = Math.max(m, days.get(i).total);
        }
        return m;
    }
}
