package com.calldetails.app;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.telecom.PhoneAccount;
import android.telecom.PhoneAccountHandle;
import android.telecom.TelecomManager;

import java.util.ArrayList;
import java.util.List;

/** Places a call from the SIM the person picked inside the app. */
final class Dialer {

    private Dialer() {
    }

    static final class Sim {
        final Object handle;
        final String label;
        /** Same id the call log keeps in PHONE_ACCOUNT_ID for calls on this SIM. */
        final String id;

        Sim(Object handle, String label, String id) {
            this.handle = handle;
            this.label = label;
            this.id = id == null ? "" : id;
        }
    }

    /** The phone's call-capable SIMs. Empty before Android 6 or without permission. */
    static List<Sim> sims(Context ctx) {
        List<Sim> out = new ArrayList<Sim>();
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
            return out;
        }
        try {
            TelecomManager tm = (TelecomManager) ctx.getSystemService(Context.TELECOM_SERVICE);
            List<PhoneAccountHandle> hs = tm.getCallCapablePhoneAccounts();
            for (int i = 0; i < hs.size(); i++) {
                PhoneAccount a = tm.getPhoneAccount(hs.get(i));
                String label = a != null && a.getLabel() != null ? a.getLabel().toString() : "";
                out.add(new Sim(hs.get(i), "SIM " + (i + 1) + (label.isEmpty() ? "" : " — " + label),
                        hs.get(i).getId()));
            }
        } catch (Throwable ignored) {
            // no phone permission yet, or no telephony
        }
        return out;
    }

    /** Digits and a leading +, nothing else. */
    static String clean(String raw) {
        String s = raw == null ? "" : raw.trim();
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (Character.isDigit(c) || (c == '+' && sb.length() == 0)) {
                sb.append(c);
            }
        }
        return sb.toString();
    }

    /** The SIM the agent last called from in the app, or null to let the phone choose. */
    static Sim workSim(Context ctx) {
        String id = Tracking.workSim(ctx);
        List<Sim> all = sims(ctx);
        for (int i = 0; i < all.size(); i++) {
            if (!id.isEmpty() && id.equals(all.get(i).id)) {
                return all.get(i);
            }
        }
        return all.size() == 1 ? all.get(0) : null;
    }

    /**
     * Places the call without an Activity, through Telecom, so a background
     * service can do it. Needs CALL_PHONE and Android 6+.
     */
    static void callInBackground(Context ctx, String number, Sim sim) {
        Uri uri = Uri.fromParts("tel", number, null);
        TelecomManager tm = (TelecomManager) ctx.getSystemService(Context.TELECOM_SERVICE);
        Bundle extras = new Bundle();
        if (sim != null) {
            extras.putParcelable(TelecomManager.EXTRA_PHONE_ACCOUNT_HANDLE,
                    (PhoneAccountHandle) sim.handle);
        }
        tm.placeCall(uri, extras);
    }

    /** Needs CALL_PHONE. sim may be null to let the phone choose. */
    static void call(Activity a, String number, Sim sim) {
        Uri uri = Uri.fromParts("tel", number, null);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && sim != null) {
            TelecomManager tm = (TelecomManager) a.getSystemService(Context.TELECOM_SERVICE);
            Bundle extras = new Bundle();
            extras.putParcelable(TelecomManager.EXTRA_PHONE_ACCOUNT_HANDLE,
                    (PhoneAccountHandle) sim.handle);
            tm.placeCall(uri, extras);
            return;
        }
        a.startActivity(new Intent(Intent.ACTION_CALL, uri));
    }
}
