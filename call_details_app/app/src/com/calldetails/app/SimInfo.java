package com.calldetails.app;

/** One SIM / subscription on the device. Plain data holder, no Android imports. */
public class SimInfo {

    public int subscriptionId = -1;
    /** 0 for the first physical slot, 1 for the second, -1 when unknown. */
    public int slotIndex = -1;
    public String iccId = "";
    public String displayName = "";
    public String carrierName = "";
    /** Number reported by the platform. Very often blank - most SIMs do not store it. */
    public String number = "";

    /** Label shown in the UI, e.g. "SIM 1 - Airtel". */
    public String label() {
        StringBuilder sb = new StringBuilder();
        sb.append("SIM ").append(slotIndex >= 0 ? (slotIndex + 1) : (subscriptionId >= 0 ? subscriptionId : 1));
        String name = notEmpty(carrierName) ? carrierName : displayName;
        if (notEmpty(name)) {
            sb.append(" - ").append(name);
        }
        return sb.toString();
    }

    /** Stable key used to remember a manually typed number in SharedPreferences. */
    public String prefKey() {
        if (slotIndex >= 0) {
            return "slot_" + slotIndex;
        }
        if (subscriptionId >= 0) {
            return "sub_" + subscriptionId;
        }
        return "sim_default";
    }

    static boolean notEmpty(String s) {
        return s != null && s.trim().length() > 0;
    }
}
