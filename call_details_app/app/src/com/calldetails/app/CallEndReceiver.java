package com.calldetails.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.telephony.TelephonyManager;

/**
 * Notices a call ending and queues an upload right away, so with tracking on
 * the call and its recording reach the server without opening the app.
 */
public class CallEndReceiver extends BroadcastReceiver {

    private static final String PREFS = "tracking_prefs";
    private static final String K_LAST = "last_call_state";

    @Override
    public void onReceive(Context ctx, Intent intent) {
        if (intent == null || !TelephonyManager.ACTION_PHONE_STATE_CHANGED.equals(intent.getAction())) {
            return;
        }
        String state = intent.getStringExtra(TelephonyManager.EXTRA_STATE);
        if (state == null) {
            return;
        }
        String last = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(K_LAST, "");
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(K_LAST, state).apply();
        boolean ended = TelephonyManager.EXTRA_STATE_IDLE.equals(state)
                && !last.isEmpty() && !TelephonyManager.EXTRA_STATE_IDLE.equals(last);
        if (ended && !Tracking.windows(ctx).isEmpty()) {
            AutoUploadService.scheduleAfterCall(ctx);
        }
    }
}
