package com.calldetails.app;

import java.util.HashMap;
import java.util.Map;

/**
 * The person doing the exporting: their name, their id, and the number behind each
 * SIM. Written into every exported row. Plain Java, no Android imports.
 */
public class Profile {

    public String name = "";
    public String id = "";

    /** SimInfo.prefKey() to the number the user typed or the phone reported. */
    public final Map<String, String> simNumbers = new HashMap<String, String>();

    /** Used when the SIM behind a call cannot be identified. */
    public String defaultNumber = "";

    public String numberFor(SimInfo sim) {
        if (sim != null) {
            String n = simNumbers.get(sim.prefKey());
            if (SimInfo.notEmpty(n)) {
                return n.trim();
            }
        }
        return SimInfo.notEmpty(defaultNumber) ? defaultNumber.trim() : "";
    }

    public void put(SimInfo sim, String number) {
        if (sim == null) {
            defaultNumber = number == null ? "" : number.trim();
            return;
        }
        simNumbers.put(sim.prefKey(), number == null ? "" : number.trim());
    }
}
