package com.calldetails.app;

import android.app.Activity;
import android.content.Context;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

/**
 * Last 7 days at a glance: three totals on top, then one row per day with a bar
 * split into connected and hung up. Read straight from the phone's call log, so
 * it works offline and includes calls that are not uploaded yet.
 */
public class PerformanceActivity extends Activity {

    private LinearLayout body;
    private final Handler main = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_performance);
        body = (LinearLayout) findViewById(R.id.weekBody);
        findViewById(R.id.btnBack).setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                finish();
            }
        });
        TimeZone tz = TimeZone.getDefault();
        long now = System.currentTimeMillis();
        SimpleDateFormat f = new SimpleDateFormat("d MMM", Locale.US);
        f.setTimeZone(tz);
        ((TextView) findViewById(R.id.txtWeekRange)).setText(
                f.format(new Date(Days.dayStart(now, Days.WINDOW - 1, tz))) + " – " + f.format(new Date(now)));
        load();
    }

    private boolean allowed() {
        return Build.VERSION.SDK_INT < 23 || checkSelfPermission(
                android.Manifest.permission.READ_CALL_LOG) == android.content.pm.PackageManager.PERMISSION_GRANTED;
    }

    private void load() {
        body.removeAllViews();
        if (!allowed()) {
            body.addView(note("Allow call log access on the main screen first."));
            return;
        }
        body.addView(note("Reading call log…"));
        final Context app = getApplicationContext();
        new Thread(new Runnable() {
            public void run() {
                WeekStats w;
                String error = null;
                long now = System.currentTimeMillis();
                TimeZone tz = TimeZone.getDefault();
                try {
                    List<SimInfo> sims = SimResolver.loadSims(app);
                    List<CallRecord> rows = CallLogReader.read(app,
                            Days.dayStart(now, Days.WINDOW - 1, tz), Long.MAX_VALUE, sims);
                    w = WeekStats.of(rows, now, tz);
                } catch (Throwable t) {
                    w = WeekStats.of(new ArrayList<CallRecord>(), now, tz);
                    error = t.getMessage() == null ? t.toString() : t.getMessage();
                }
                final WeekStats fw = w;
                final String fe = error;
                main.post(new Runnable() {
                    public void run() {
                        if (!isFinishing()) {
                            show(fw, fe);
                        }
                    }
                });
            }
        }, "week-stats").start();
    }

    private void show(WeekStats w, String error) {
        body.removeAllViews();
        if (error != null) {
            body.addView(note("Could not read the call log: " + error));
            return;
        }
        // Totals
        LinearLayout tiles = new LinearLayout(this);
        tiles.setOrientation(LinearLayout.HORIZONTAL);
        tiles.addView(tile(String.valueOf(w.all.total), "Total calls", color(R.color.primary_dark)), weight(0, 4));
        tiles.addView(tile(String.valueOf(w.all.connected), "Connected", color(R.color.ok)), weight(4, 4));
        tiles.addView(tile(String.valueOf(w.all.hangup), "Hang-up", color(R.color.hangup)), weight(4, 0));
        body.addView(tiles);

        TextView sub = note(w.all.connectRate() + "% connected  ·  " + w.all.dialled + " dialled  ·  talk time "
                + CsvCore.durationHms(w.all.talkSec)
                + "\nHang-up: " + w.all.notAnswered + " not answered · " + w.all.missed + " missed · "
                + w.all.rejected + " rejected");
        sub.setPadding(dp(2), dp(10), dp(2), dp(14));
        body.addView(sub);

        // Days, today first
        LinearLayout card = card();
        TimeZone tz = TimeZone.getDefault();
        SimpleDateFormat f = new SimpleDateFormat("EEE, d MMM", Locale.US);
        f.setTimeZone(tz);
        int max = w.maxTotal();
        for (int i = 0; i < w.days.size(); i++) {
            WeekStats.Day d = w.days.get(i);
            String label = d.daysAgo == 0 ? "Today" : d.daysAgo == 1 ? "Yesterday"
                    : f.format(new Date(d.startMillis));
            card.addView(dayRow(label, d, max, i < w.days.size() - 1));
        }
        body.addView(card);

        LinearLayout legend = new LinearLayout(this);
        legend.setOrientation(LinearLayout.HORIZONTAL);
        legend.setGravity(Gravity.CENTER_VERTICAL);
        legend.setPadding(dp(2), dp(12), dp(2), dp(4));
        legend.addView(dot(color(R.color.sky)));
        legend.addView(small(" Connected     "));
        legend.addView(dot(color(R.color.hangup)));
        legend.addView(small(" Hang-up"));
        body.addView(legend);
        TextView n = note(getString(R.string.week_note));
        n.setTextSize(11);
        body.addView(n);
    }

    // ---------------------------------------------------------------- views

    private View dayRow(String label, WeekStats.Day d, int max, boolean divider) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.VERTICAL);
        row.setPadding(0, dp(10), 0, dp(10));

        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        TextView name = text(label, 14, color(R.color.text));
        name.setTypeface(null, Typeface.BOLD);
        top.addView(name, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        top.addView(text(d.total == 0 ? "No calls"
                : d.total + " total  ·  " + d.connected + " connected  ·  " + d.hangup + " hang-up",
                12, color(R.color.text_dim)));
        row.addView(top);

        // Bar: its length is the day's total against the busiest day.
        LinearLayout track = new LinearLayout(this);
        track.setOrientation(LinearLayout.HORIZONTAL);
        track.setBackground(round(color(R.color.bar_track), 4));
        LinearLayout.LayoutParams tp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(8));
        tp.topMargin = dp(8);
        track.setWeightSum(max);
        if (d.connected > 0) {
            View c = new View(this);
            c.setBackground(round(color(R.color.sky), 4));
            track.addView(c, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, d.connected));
        }
        if (d.hangup > 0) {
            View h = new View(this);
            h.setBackground(round(color(R.color.hangup), 4));
            LinearLayout.LayoutParams hp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, d.hangup);
            if (d.connected > 0) {
                hp.leftMargin = dp(2);
            }
            track.addView(h, hp);
        }
        row.addView(track, tp);

        if (!divider) {
            return row;
        }
        LinearLayout wrap = new LinearLayout(this);
        wrap.setOrientation(LinearLayout.VERTICAL);
        wrap.addView(row);
        View line = new View(this);
        line.setBackgroundColor(color(R.color.stroke));
        wrap.addView(line, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 1));
        return wrap;
    }

    private View tile(String value, String label, int valueColor) {
        LinearLayout t = new LinearLayout(this);
        t.setOrientation(LinearLayout.VERTICAL);
        t.setGravity(Gravity.CENTER_HORIZONTAL);
        t.setBackgroundResource(R.drawable.card);
        t.setPadding(dp(8), dp(14), dp(8), dp(14));
        TextView v = text(value, 26, valueColor);
        v.setTypeface(null, Typeface.BOLD);
        t.addView(v);
        t.addView(text(label, 12, color(R.color.text_dim)));
        return t;
    }

    private LinearLayout card() {
        LinearLayout c = new LinearLayout(this);
        c.setOrientation(LinearLayout.VERTICAL);
        c.setBackgroundResource(R.drawable.card);
        c.setPadding(dp(16), dp(6), dp(16), dp(6));
        return c;
    }

    private View dot(int c) {
        View v = new View(this);
        v.setBackground(round(c, 5));
        v.setLayoutParams(new LinearLayout.LayoutParams(dp(10), dp(10)));
        return v;
    }

    private TextView small(String s) {
        return text(s, 12, color(R.color.text_dim));
    }

    private TextView note(String s) {
        TextView t = text(s, 12, color(R.color.text_dim));
        t.setPadding(dp(2), dp(4), dp(2), dp(4));
        return t;
    }

    private TextView text(String s, float sp, int c) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(c);
        return t;
    }

    private GradientDrawable round(int c, int radiusDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(c);
        g.setCornerRadius(dp(radiusDp));
        return g;
    }

    private LinearLayout.LayoutParams weight(int leftDp, int rightDp) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1);
        p.leftMargin = dp(leftDp);
        p.rightMargin = dp(rightDp);
        return p;
    }

    @SuppressWarnings("deprecation")
    private int color(int id) {
        return getResources().getColor(id);
    }

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density + 0.5f);
    }
}
