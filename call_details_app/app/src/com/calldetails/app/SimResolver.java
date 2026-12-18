package com.calldetails.app;

import android.content.Context;
import android.net.Uri;
import android.os.Build;
import android.telecom.PhoneAccount;
import android.telecom.PhoneAccountHandle;
import android.telecom.TelecomManager;
import android.telephony.SubscriptionInfo;
import android.telephony.SubscriptionManager;
import android.telephony.TelephonyManager;
import android.util.Log;

import java.util.ArrayList;
import java.util.List;

/**
 * Reads the device's SIM / subscription list. Every platform call here is optional:
 * OEMs, permission state and Android version all change what is available, so each
 * lookup is guarded and simply contributes whatever it manages to find.
 */
public final class SimResolver {

    private static final String TAG = "SimResolver";

    private SimResolver() {
    }

    public static List<SimInfo> loadSims(Context ctx) {
        List<SimInfo> sims = new ArrayList<SimInfo>();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP_MR1) {
            addFromSubscriptionManager(ctx, sims);
        }
        if (sims.isEmpty()) {
            addFromTelephonyManager(ctx, sims);
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            enrichFromTelecom(ctx, sims);
        }
        return sims;
    }

    /** Primary source on API 22+. Needs READ_PHONE_STATE. */
    private static void addFromSubscriptionManager(Context ctx, List<SimInfo> out) {
        try {
            SubscriptionManager sm =
                    (SubscriptionManager) ctx.getSystemService(Context.TELEPHONY_SUBSCRIPTION_SERVICE);
            if (sm == null) {
                return;
            }
            List<SubscriptionInfo> list = sm.getActiveSubscriptionInfoList();
            if (list == null) {
                return;
            }
            for (int i = 0; i < list.size(); i++) {
                SubscriptionInfo si = list.get(i);
                if (si == null) {
                    continue;
                }
                SimInfo s = new SimInfo();
                s.subscriptionId = si.getSubscriptionId();
                s.slotIndex = si.getSimSlotIndex();
                s.iccId = str(si.getIccId());
                s.displayName = str(si.getDisplayName());
                s.carrierName = str(si.getCarrierName());
                s.number = str(si.getNumber());
                out.add(s);
            }
        } catch (SecurityException e) {
            Log.w(TAG, "no permission for subscription list: " + e.getMessage());
        } catch (Throwable t) {
            // Some OEM builds throw from inside the framework here.
            Log.w(TAG, "subscription list failed: " + t);
        }
    }

    /** Fallback for API 21 or when the subscription list is unavailable. */
    private static void addFromTelephonyManager(Context ctx, List<SimInfo> out) {
        try {
            TelephonyManager tm = (TelephonyManager) ctx.getSystemService(Context.TELEPHONY_SERVICE);
            if (tm == null) {
                return;
            }
            SimInfo s = new SimInfo();
            s.slotIndex = 0;
            s.carrierName = str(tm.getSimOperatorName());
            s.displayName = s.carrierName;
            s.number = line1Number(ctx);
            out.add(s);
        } catch (Throwable t) {
            Log.w(TAG, "telephony fallback failed: " + t);
        }
    }

    /**
     * Telecom phone accounts sometimes carry the subscriber number even when
     * SubscriptionInfo.getNumber() is blank, so it is worth a second look.
     */
    private static void enrichFromTelecom(Context ctx, List<SimInfo> sims) {
        if (sims.isEmpty()) {
            return;
        }
        try {
            TelecomManager tcm = (TelecomManager) ctx.getSystemService(Context.TELECOM_SERVICE);
            if (tcm == null) {
                return;
            }
            List<PhoneAccountHandle> handles = tcm.getCallCapablePhoneAccounts();
            if (handles == null) {
                return;
            }
            for (int i = 0; i < handles.size(); i++) {
                PhoneAccountHandle h = handles.get(i);
                if (h == null) {
                    continue;
                }
                SimInfo sim = SimMatcher.match(sims, h.getId());
                if (sim == null || SimInfo.notEmpty(sim.number)) {
                    continue;
                }
                PhoneAccount acct = tcm.getPhoneAccount(h);
                if (acct == null) {
                    continue;
                }
                String n = fromTelUri(acct.getAddress());
                if (!SimInfo.notEmpty(n)) {
                    n = fromTelUri(acct.getSubscriptionAddress());
                }
                if (SimInfo.notEmpty(n)) {
                    sim.number = n;
                }
                if (!SimInfo.notEmpty(sim.displayName)) {
                    sim.displayName = str(acct.getLabel());
                }
            }
        } catch (SecurityException e) {
            Log.w(TAG, "no permission for telecom accounts: " + e.getMessage());
        } catch (Throwable t) {
            Log.w(TAG, "telecom lookup failed: " + t);
        }
    }

    /** Legacy single-SIM number. Blank on most modern devices and carriers. */
    public static String line1Number(Context ctx) {
        try {
            TelephonyManager tm = (TelephonyManager) ctx.getSystemService(Context.TELEPHONY_SERVICE);
            if (tm == null) {
                return "";
            }
            return str(tm.getLine1Number());
        } catch (SecurityException e) {
            return "";
        } catch (Throwable t) {
            return "";
        }
    }

    private static String fromTelUri(Uri uri) {
        if (uri == null) {
            return "";
        }
        String part = uri.getSchemeSpecificPart();
        if (part == null) {
            part = uri.toString();
        }
        return part.trim();
    }

    private static String str(CharSequence cs) {
        return cs == null ? "" : cs.toString().trim();
    }
}
