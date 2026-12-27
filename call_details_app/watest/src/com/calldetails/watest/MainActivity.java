package com.calldetails.watest;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStreamReader;
import java.util.ArrayList;

/** One screen: is access on, the last WhatsApp calls seen, and a button to share the logs. */
public class MainActivity extends Activity {

    private TextView status;
    private TextView calls;
    private Button access;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        int pad = (int) (16 * getResources().getDisplayMetrics().density);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(pad, pad, pad, pad);

        TextView title = new TextView(this);
        title.setText("WhatsApp call test");
        title.setTextSize(22);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        root.addView(title);

        TextView help = new TextView(this);
        help.setText("1. Notification access ON karo.\n"
                + "2. Aaj normal tarah WhatsApp calls karo (incoming, outgoing, missed).\n"
                + "3. Shaam ko 'Logs share karo' daba ke team lead ko bhejo.\n\n"
                + "Ye app sirf WhatsApp call ka time aur naam note karta hai. "
                + "Messages ya call ki awaaz kabhi nahi padhta.");
        help.setPadding(0, pad / 2, 0, pad / 2);
        root.addView(help);

        status = new TextView(this);
        status.setTextSize(16);
        root.addView(status);

        access = new Button(this);
        access.setText("Notification access ON karo");
        access.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                startActivity(new Intent("android.settings.ACTION_NOTIFICATION_LISTENER_SETTINGS"));
            }
        });
        root.addView(access);

        Button share = new Button(this);
        share.setText("Logs share karo");
        share.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                shareLogs();
            }
        });
        root.addView(share);

        TextView h2 = new TextView(this);
        h2.setText("\nAakhri WhatsApp calls");
        h2.setTypeface(Typeface.DEFAULT_BOLD);
        root.addView(h2);

        calls = new TextView(this);
        calls.setTypeface(Typeface.MONOSPACE);
        calls.setTextSize(12);
        root.addView(calls);

        ScrollView sv = new ScrollView(this);
        sv.addView(root);
        setContentView(sv);
    }

    @Override
    protected void onResume() {
        super.onResume();
        boolean on = accessOn();
        status.setText(on ? "Access: ON - tracking chalu hai" : "Access: OFF - pehle ON karo");
        status.setTextColor(on ? 0xFF1B7F3B : 0xFFC62828);
        access.setVisibility(on ? View.GONE : View.VISIBLE);
        calls.setText(lastCalls());
    }

    private boolean accessOn() {
        String flat = Settings.Secure.getString(getContentResolver(), "enabled_notification_listeners");
        String me = new ComponentName(this, WaCallListener.class).flattenToString();
        return flat != null && flat.contains(me);
    }

    private String lastCalls() {
        File f = Log2.file(this, Log2.CALLS);
        if (!f.isFile()) {
            return "Abhi koi WhatsApp call nahi mili.";
        }
        ArrayList<String> lines = new ArrayList<String>();
        try {
            BufferedReader r = new BufferedReader(new InputStreamReader(new FileInputStream(f), "UTF-8"));
            String l;
            boolean first = true;
            while ((l = r.readLine()) != null) {
                if (first) {
                    first = false;
                    continue;
                }
                String[] p = l.split(",");
                if (p.length >= 5) {
                    lines.add(p[0].substring(Math.min(11, p[0].length())) + "  " + p[2] + "s  "
                            + p[4] + "  " + p[3]);
                }
            }
            r.close();
        } catch (Exception e) {
            return "Log padh nahi paya: " + e.getMessage();
        }
        StringBuilder sb = new StringBuilder();
        for (int i = lines.size() - 1; i >= 0 && i >= lines.size() - 20; i--) {
            sb.append(lines.get(i)).append('\n');
        }
        return sb.length() == 0 ? "Abhi koi WhatsApp call nahi mili." : sb.toString();
    }

    private void shareLogs() {
        ArrayList<Uri> uris = new ArrayList<Uri>();
        for (String n : new String[]{Log2.CALLS, Log2.RAW}) {
            if (Log2.file(this, n).isFile()) {
                uris.add(LogProvider.uriFor(n));
            }
        }
        if (uris.isEmpty()) {
            calls.setText("Share karne ke liye abhi kuch nahi hai.");
            return;
        }
        Intent i = new Intent(Intent.ACTION_SEND_MULTIPLE);
        i.setType("text/plain");
        i.putParcelableArrayListExtra(Intent.EXTRA_STREAM, uris);
        i.putExtra(Intent.EXTRA_SUBJECT, "WA call test logs - " + android.os.Build.MODEL);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        startActivity(Intent.createChooser(i, "Logs share karo"));
    }
}
