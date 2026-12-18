package com.calldetails.app;

/**
 * One row of the call log. Plain data holder with no Android dependencies so the
 * CSV logic around it can be unit tested on a desktop JVM.
 */
public class CallRecord {

    /** Raw NUMBER column. May be null, empty or a sentinel like "-1". */
    public String number = "";
    /** CallLog.Calls.DATE - epoch millis, UTC. */
    public long dateMillis;
    /** CallLog.Calls.DURATION - seconds. */
    public long durationSec;
    /** CallLog.Calls.TYPE - see CsvCore.TYPE_*. */
    public int type;
    /** CallLog.Calls.NUMBER_PRESENTATION - see CsvCore.PRESENTATION_*. */
    public int presentation = CsvCore.PRESENTATION_ALLOWED;
    /** CallLog.Calls.CACHED_NAME. */
    public String contactName = "";
    /** CallLog.Calls.PHONE_ACCOUNT_ID - subscription id or ICCID, device dependent. */
    public String phoneAccountId = "";
    /** CallLog.Calls.VIA_NUMBER (API 24+) - the local number the call went through. */
    public String viaNumber = "";

    /** Resolved local number ("my number") for this call. */
    public String myNumber = "";
    /** SIM slot index, or -1 when unknown. */
    public int simSlot = -1;
    /** Carrier / display name of the SIM, or "" when unknown. */
    public String simName = "";
    /** Made while tracking was switched on. */
    public boolean tracked;

    public CallRecord() {
    }

    /** Convenience constructor used by the tests. */
    public CallRecord(String number, long dateMillis, long durationSec, int type) {
        this.number = number;
        this.dateMillis = dateMillis;
        this.durationSec = durationSec;
        this.type = type;
    }
}
