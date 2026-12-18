import com.calldetails.app.CallRecord;
import com.calldetails.app.CsvCore;
import com.calldetails.app.WeekStats;

import java.util.ArrayList;
import java.util.List;
import java.util.TimeZone;

/** Run: build/test.sh  (plain javac + java, no Android needed). */
public class WeekStatsTest {
    static int fails;

    static void eq(String what, long want, long got) {
        if (want != got) {
            fails++;
            System.out.println("FAIL " + what + ": want " + want + " got " + got);
        }
    }

    public static void main(String[] a) {
        TimeZone ist = TimeZone.getTimeZone("Asia/Kolkata");
        long now = 1797600000000L;               // 18 Dec 2026, 18:10 IST
        long todayStart = com.calldetails.app.Days.dayStart(now, 0, ist);
        long h = 3600 * 1000L;
        List<CallRecord> r = new ArrayList<CallRecord>();
        r.add(new CallRecord("9876543210", todayStart + h, 65, CsvCore.TYPE_OUTGOING));      // connected, dialled
        r.add(new CallRecord("9876543211", todayStart + 2 * h, 0, CsvCore.TYPE_OUTGOING));   // not answered
        r.add(new CallRecord("9876543212", todayStart + 3 * h, 0, CsvCore.TYPE_MISSED));     // missed
        r.add(new CallRecord("9876543213", todayStart + 4 * h, 0, CsvCore.TYPE_REJECTED));   // rejected
        r.add(new CallRecord("9876543214", todayStart + 5 * h, 30, CsvCore.TYPE_INCOMING));  // connected
        r.add(new CallRecord("9876543215", todayStart - 1, 10, CsvCore.TYPE_OUTGOING));      // yesterday 23:59
        r.add(new CallRecord("9876543216", todayStart - 6 * 24 * h + h, 0, CsvCore.TYPE_OUTGOING)); // 6 days ago
        r.add(new CallRecord("9876543217", todayStart - 7 * 24 * h + h, 99, CsvCore.TYPE_OUTGOING)); // too old
        r.add(new CallRecord("9876543218", now + h, 5, CsvCore.TYPE_OUTGOING));              // future clock: ignored

        WeekStats w = WeekStats.of(r, now, ist);
        WeekStats.Day t = w.days.get(0);
        eq("days", 7, w.days.size());
        eq("today total", 5, t.total);
        eq("today connected", 2, t.connected);
        eq("today hangup", 3, t.hangup);
        eq("today dialled", 2, t.dialled);
        eq("today notAnswered", 1, t.notAnswered);
        eq("today missed", 1, t.missed);
        eq("today rejected", 1, t.rejected);
        eq("today talk", 95, t.talkSec);
        eq("today rate", 40, t.connectRate());
        eq("yesterday total", 1, w.days.get(1).total);
        eq("6 days ago total", 1, w.days.get(6).total);
        eq("all total", 7, w.all.total);
        eq("all connected + hangup", w.all.total, w.all.connected + w.all.hangup);
        eq("max", 5, w.maxTotal());
        eq("empty rate", 0, WeekStats.of(null, now, ist).all.connectRate());
        if (fails > 0) {
            System.exit(1);
        }
        System.out.println("WeekStatsTest: all passed");
    }
}
