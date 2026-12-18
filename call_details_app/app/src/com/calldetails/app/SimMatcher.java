package com.calldetails.app;

import java.util.List;

/**
 * Maps a call log PHONE_ACCOUNT_ID onto one of the device's SIMs, and decides which
 * value ends up in the my_number column.
 *
 * PHONE_ACCOUNT_ID is not standardised: depending on the OEM it holds the
 * subscription id, the full ICCID, a truncated ICCID, or the slot index. All of
 * those shapes are handled here. Pure Java so it can be unit tested.
 */
public final class SimMatcher {

    private SimMatcher() {
    }

    /** Shortest prefix overlap accepted when comparing a truncated ICCID. */
    private static final int MIN_ICCID_OVERLAP = 6;

    /**
     * @return the matching SIM, or null when the account id cannot be tied to one.
     */
    public static SimInfo match(List<SimInfo> sims, String phoneAccountId) {
        if (sims == null || sims.isEmpty()) {
            return null;
        }
        String id = phoneAccountId == null ? "" : phoneAccountId.trim();
        if (id.isEmpty()) {
            // Single SIM devices routinely leave the column blank.
            return sims.size() == 1 ? sims.get(0) : null;
        }

        // 1. subscription id, the most common encoding.
        for (int i = 0; i < sims.size(); i++) {
            SimInfo s = sims.get(i);
            if (s.subscriptionId >= 0 && id.equals(String.valueOf(s.subscriptionId))) {
                return s;
            }
        }

        // 2. full ICCID.
        for (int i = 0; i < sims.size(); i++) {
            SimInfo s = sims.get(i);
            if (SimInfo.notEmpty(s.iccId) && id.equalsIgnoreCase(s.iccId.trim())) {
                return s;
            }
        }

        // 3. truncated ICCID on either side. Samsung and a few others shorten it.
        for (int i = 0; i < sims.size(); i++) {
            SimInfo s = sims.get(i);
            if (!SimInfo.notEmpty(s.iccId)) {
                continue;
            }
            String icc = s.iccId.trim();
            int overlap = Math.min(icc.length(), id.length());
            if (overlap >= MIN_ICCID_OVERLAP) {
                if (icc.regionMatches(true, 0, id, 0, overlap)) {
                    return s;
                }
            }
        }

        // 4. slot index. Only meaningful once the ids above have all failed, and
        //    only when no SIM claims that value as its subscription id.
        for (int i = 0; i < sims.size(); i++) {
            SimInfo s = sims.get(i);
            if (s.slotIndex >= 0 && id.equals(String.valueOf(s.slotIndex))) {
                return s;
            }
        }

        // 5. give up gracefully on single SIM devices with an odd account id.
        return sims.size() == 1 ? sims.get(0) : null;
    }

    /**
     * Decides the my_number value for one call.
     *
     * VIA_NUMBER comes first because it is recorded per call by the telephony
     * stack: it says which local number that specific call actually went through.
     * A number the user typed is a per-SIM fallback, and on a single SIM device it
     * gets applied to every row including ones that went via a different account,
     * so it must not overwrite the real per-call value.
     *
     * @param viaNumber CallLog VIA_NUMBER for this row, usually blank
     * @param sim       matched SIM, may be null
     * @param override  number the user typed for that SIM, may be null
     * @param line1     TelephonyManager line 1 number, only trusted on single SIM
     * @param singleSim true when the device reports exactly one active SIM
     */
    /**
     * Fills in my_number on every row from the current profile. Called again after
     * each profile edit, so the numbers the user types show up immediately without
     * re-reading the call log.
     */
    public static void applyProfile(List<CallRecord> records, List<SimInfo> sims,
                                    Profile profile, String line1) {
        if (records == null) {
            return;
        }
        boolean singleSim = sims != null && sims.size() == 1;
        for (int i = 0; i < records.size(); i++) {
            CallRecord r = records.get(i);
            SimInfo sim = match(sims, r.phoneAccountId);
            String fromProfile = profile == null ? "" : profile.numberFor(sim);
            r.myNumber = resolveMyNumber(r.viaNumber, sim, fromProfile, line1, singleSim);
        }
    }

    public static String resolveMyNumber(String viaNumber, SimInfo sim, String override,
                                         String line1, boolean singleSim) {
        if (SimInfo.notEmpty(viaNumber)) {
            return viaNumber.trim();
        }
        if (SimInfo.notEmpty(override)) {
            return override.trim();
        }
        if (sim != null && SimInfo.notEmpty(sim.number)) {
            return sim.number.trim();
        }
        if (singleSim && SimInfo.notEmpty(line1)) {
            return line1.trim();
        }
        return "";
    }
}
