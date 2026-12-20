package com.calldetails.app;

import android.app.Activity;
import android.os.Bundle;
import android.widget.Toast;

/**
 * Opened from the "Tap to call" notification when the phone would not let the
 * app place a desktop call from the background. Places it and closes.
 */
public class DeskCallActivity extends Activity {

    static final String EXTRA_ID = "id";
    static final String EXTRA_NUMBER = "number";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        long id = getIntent().getLongExtra(EXTRA_ID, 0);
        String number = getIntent().getStringExtra(EXTRA_NUMBER);
        DeskCalls.Active a = DeskCalls.active(this);
        if (number != null && a != null && a.id == id) {
            // The wait for the call to start begins now, not when the request came.
            DeskCalls.setActive(this, id, number, System.currentTimeMillis());
            Tracking.addDial(this, number);
            Tracking.addDeskDial(this, number);
            try {
                Dialer.call(this, number, Dialer.workSim(this));
            } catch (Throwable t) {
                Toast.makeText(this, "Could not place the call: " + t.getMessage(), Toast.LENGTH_LONG).show();
            }
        } else {
            Toast.makeText(this, "This call request has expired.", Toast.LENGTH_SHORT).show();
        }
        finish();
    }
}
