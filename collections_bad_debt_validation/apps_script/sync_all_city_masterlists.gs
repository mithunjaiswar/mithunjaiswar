// 0 DP sheet (raw_v2)  ->  sab city Agent Tracking sheets > Calling_Masterlist
// Ek hi script, 0 DP sheet me lagani hai. City list City_sheet tab se aati hai:
//   A = city sheet link, C = tab name (Calling_Masterlist), E = sheet name "[<City> Collections] Agent Tracking".
//   J = last run time, K = status (SUCCESS / FAIL - reason / SKIP - reason).
// Logic purani 7 city scripts jaisa hi hai (DEST_MAP, BV:CF agent input ID se wapas lagta hai, C kabhi nahi likha jata).
// Badlav: row count match hata diya. Sirf ye check hota hai ki SQL Automation ka raw_v2 (A4 wali row) status
//   "GSHEET: SUCCESS" hai. Success hai toh run hoga, nahi toh sab city pe SKIP likh ke ruk jayega.
// Logic badalna ho toh sirf yahi ek script badalni hai.

const CFG = {
  SOURCE_TAB: 'raw_v2',
  CITY_TAB: 'City_sheet',
  CITY_FIRST_ROW: 2,
  COL_LINK: 1,      // A
  COL_TAB: 3,       // C
  COL_NAME: 5,      // E
  COL_TIME: 10,     // J
  COL_STATUS: 11,   // K
  AUTO_ID: '1uKeBnDSiKO1Lyei-vadU66P3nUFfCL_pUemyKq4r7QE',
  AUTO_TAB: 'collections_queries',
  AUTO_START_CELL: 'A4',   // current week wali raw_v2 row (A15001 wali last week hai, wo nahi dekhte)
  FORCE: false,            // true = status check skip (sirf manual paste ke baad)
  HEADER_ROW: 2,           // raw_v2 header row
  SRC_FIRST_ROW: 4,        // raw_v2 data starts here
  DEST_DATA_COLS: 73,      // A:BU
  REMARK_START_COL: 74,    // BV
  REMARK_COLS: 11,         // BV:CF
  LAST_OUTPUT_COL: 84,     // CF (CG = Actioning Tag formula, never written)
  ZERO_DP_SRC: 'Deposit Bucket at Allocation',
  ZERO_DP_YES: 'Yes - (Please pitch Own Now / DTO)',
};

const DEST_MAP = [
   /* A  week                          */ 'Week (Mon)',
   /* B  date                          */ '__REFRESH_DATE__',
   /* C  agent_username                */ null,
   /* D  partner_et_id                 */ 'Employee ID',
   /* E  lead_id                       */ 'Lead ID',
   /* F  partner_name                  */ 'Pilot Name',
   /* G  city                          */ 'City',
   /* H  product_type                  */ 'Product',
   /* I  elc_filter                    */ 'ELC / Non-ELC',
   /* J  car_numbers                   */ 'Car Numbers (now)',
   /* K  OS_Bucket                     */ 'OS Bucket',
   /* L  DP_Bucket                     */ 'Deposit Bucket Now',
   /* M  negative_os                   */ 'Weekly OS to Collect (Rs)',
   /* N  total_recovery                */ 'Collected This Week (Rs)',
   /* O  net_os                        */ 'Weekly OS Left (Rs)',
   /* P  recovery_pct                  */ 'Collection %',
   /* Q  razorpay_recovery             */ 'Razorpay (Rs)',
   /* R  other_recovery                */ 'Other Payment (Rs)',
   /* S  phonepe_recovery              */ 'PhonePe (Rs)',
   /* T  adjustments                   */ 'Positive Adjustment (Rs)',
   /* U  dp_to_os                      */ 'Deposit to OS (Rs)',
   /* V  current_deposit               */ 'Deposit Now (Rs)',
   /* W  active / inactive             */ 'Has Car Now',
   /* X  last_payment_habit            */ 'Payment Habit',
   /* Y  Last Week OS                  */ 'Last Week Closing OS (Rs)',
   /* Z  Car Count                     */ 'Cars Held This Week',
   /* AA Current Week Rented Days      */ 'Days Rented This Week',
   /* AB Current Week Lease Rent       */ 'Rent This Week (Rs)',
   /* AC Current Week fare_total       */ 'Uber Earnings (Rs)',
   /* AD Current Week Cash Collected   */ 'Cash Collected (Rs)',
   /* AE Current Week subscription     */ 'Uber Subscription (Rs)',
   /* AF Total Current OS              */ 'Live OS Now (Rs)',
   /* AG Current OS Surpass SD         */ 'Live OS + Deposit (Rs)',
   /* AH Is_in Car Recovery            */ 'In Car Recovery',
   /* AI Critical - Now (EOD)          */ '__CRITICAL_EOD__',
   /* AJ last_week_active_days         */ 'Days With Car (last week)',
   /* AK last_week_nd_days             */ 'Not-Driven Days (last week)',
   /* AL current_week_active_days      */ 'Days With Car',
   /* AM current_week_nd_days          */ 'Not-Driven Days',
   /* AN current_week_gps_kms          */ 'GPS km',
   /* AO current_week_uber_kms         */ 'Uber km',
   /* AP current_week_dead_kms         */ 'Dead km',
   /* AQ current_week_uber_trips       */ 'Uber Trips',
   /* AR last_paid_date                */ 'Last Paid Date',
   /* AS last_jama_date                */ 'Last Jama Date (4 weeks)',
   /* AT att_total                     */ 'Calls Attempted (week)',
   /* AU conn_total                    */ 'Calls Connected (week)',
   /* AV last_attempt_time             */ 'Last Attempt Time',
   /* AW last_connect_time             */ 'Last Connect Time',
   /* AX last_disposition              */ 'Last Disposition',
   /* AY att_today                     */ 'Calls Attempted Today',
   /* AZ conn_today                    */ 'Calls Connected Today',
   /* BA GPS_Tag                       */ 'GPS Yesterday',
   /* BB allocation_type               */ 'Allocation Type (D2O)',
   /* BC actioning_type                */ 'Actioning Type',
   /* BD acceptance_rate               */ 'Acceptance Rate',
   /* BE trip_tier                     */ 'Trip Tier',
   /* BF target_trips                  */ null,   // not in raw_v2
   /* BG min_remaining_trips           */ null,   // not in raw_v2
   /* BH Collections Tag               */ 'Collection Status',
   /* BI Critical - Morning List       */ 'Morning List Status',
   /* BJ ND Tag                        */ 'Not Driven Yesterday',
   /* BK RANK                          */ 'Rank in City',
   /* BL Car_Recovery Pending TAT      */ 'Recovery Pending Days',
   /* BM L2W 1% to 80%                 */ 'L2W Payment Tag',
   /* BN last_jama_date (1w)           */ 'Last Jama Date (this + last week)',
   /* BO Last Week OS + Recovery       */ 'Last Week OS + Recovery (Rs)',
   /* BP car_model                     */ 'Car Model (now)',
   /* BQ Stage Today                   */ 'Stage Today',
   /* BR Action Tag                    */ 'Action To Take',
   /* BS Joined at 0 Deposit (24-Nov)  */ '__ZERO_DP__',
   /* BT allocation_date (last join)   */ 'Last Join Date',
   /* BU Yesterday Remarks             */ 'Yesterday Remarks',   // 20-Nov: from raw_v2 (DB snapshot of yesterday's calls)
 ];
const clean_ = v => String(v ?? '').trim();
const now_ = () => Utilities.formatDate(new Date(), 'Asia/Kolkata', 'yyyy-MM-dd HH:mm:ss');

// Main function: isi ko trigger / button pe lagana hai.
function syncAllCityMasterlists() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(10000)) { Logger.log('Pehle wala run abhi chal raha hai. Skip.'); return; }
  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const citySheet = ss.getSheetByName(CFG.CITY_TAB);
    if (!citySheet) throw new Error(`${CFG.CITY_TAB} tab nahi mila.`);
    const nCity = Math.max(0, citySheet.getLastRow() - CFG.CITY_FIRST_ROW + 1);
    if (!nCity) { Logger.log('City_sheet me koi city nahi.'); return; }
    const cityRows = citySheet.getRange(CFG.CITY_FIRST_ROW, 1, nCity, CFG.COL_NAME).getValues();

    const writeStatus = (i, text) => {
      citySheet.getRange(CFG.CITY_FIRST_ROW + i, CFG.COL_TIME, 1, 2).setValues([[now_(), text]]);
    };

    // ---------- 1. Source ready? (sirf SUCCESS check) ----------
    let src;
    try {
      if (!CFG.FORCE) {
        const st = readAutoStatus_(ss.getId());
        if (!/GSHEET: SUCCESS/.test(st)) throw new Error(`SKIP - raw_v2 abhi update ho raha hai / fail hua (${st || 'automation row nahi mili'})`);
      }
      src = readSource_(ss);
    } catch (err) {
      const msg = String(err.message || err);
      cityRows.forEach((r, i) => { if (clean_(r[0])) writeStatus(i, msg.startsWith('SKIP') ? msg : 'FAIL - ' + msg); });
      SpreadsheetApp.flush();
      Logger.log(msg);
      return;
    }

    // ---------- 2. Har city ----------
    cityRows.forEach((r, i) => {
      const link = clean_(r[CFG.COL_LINK - 1]);
      if (!link) return;
      try {
        const res = syncCity_(src, link, clean_(r[CFG.COL_TAB - 1]) || 'Calling_Masterlist', cityFromName_(r[CFG.COL_NAME - 1]));
        writeStatus(i, `SUCCESS - ${res.ids} IDs (week ${src.curWeek}, 0 DP ${res.zeroDp}, raw_v2 ${src.refreshTime})`);
      } catch (err) {
        writeStatus(i, 'FAIL - ' + String(err.message || err));
      }
      SpreadsheetApp.flush();
    });
  } finally {
    lock.releaseLock();
  }
}

// "[Delhi NCR Collections] Agent Tracking" -> "delhi ncr"
function cityFromName_(name) {
  const m = clean_(name).match(/^\[(.+?)\s+Collections\]/i);
  if (!m) throw new Error(`City naam nahi mila (col E: "${clean_(name)}")`);
  return m[1].trim().toLowerCase();
}

function readAutoStatus_(sourceId) {
  const auto = SpreadsheetApp.openById(CFG.AUTO_ID).getSheetByName(CFG.AUTO_TAB);
  const av = auto.getRange(1, 1, auto.getLastRow(), 10).getValues(); // A:J
  const ar = av.find(r => clean_(r[3]) === sourceId && clean_(r[4]) === CFG.SOURCE_TAB
                          && clean_(r[5]).toUpperCase() === CFG.AUTO_START_CELL);
  return ar ? clean_(ar[9]) : '';                                    // J = status
}

// raw_v2 ek hi baar padhte hain, sab city isi se.
function readSource_(ss) {
  const source = ss.getSheetByName(CFG.SOURCE_TAB);
  if (!source) throw new Error('raw_v2 tab nahi mila.');
  if (DEST_MAP.length !== CFG.DEST_DATA_COLS) throw new Error(`DEST_MAP me ${DEST_MAP.length} cols, ${CFG.DEST_DATA_COLS} chahiye.`);

  const headers = source.getRange(CFG.HEADER_ROW, 1, 1, source.getLastColumn()).getValues()[0].map(clean_);
  const idx = {};
  headers.forEach((h, i) => { if (h && !(h in idx)) idx[h] = i; });
  const missing = DEST_MAP.filter(n => n && !n.startsWith('__') && !(n in idx));
  ['Week (Mon)', 'Employee ID', 'City', 'Risk - That Day (EOD)', CFG.ZERO_DP_SRC]
    .forEach(n => { if (!(n in idx)) missing.push(n); });
  if (missing.length) throw new Error('raw_v2 me ye columns nahi mile: ' + [...new Set(missing)].join(', '));

  const neededCols = Math.max(...DEST_MAP.filter(n => n && !n.startsWith('__')).map(n => idx[n]),
                              idx['Risk - That Day (EOD)'], idx[CFG.ZERO_DP_SRC]) + 1;
  const srcCount = Math.max(0, source.getLastRow() - CFG.SRC_FIRST_ROW + 1);
  const rows = srcCount > 0 ? source.getRange(CFG.SRC_FIRST_ROW, 1, srcCount, neededCols).getValues() : [];
  const iId = idx['Employee ID'];
  if (!rows.some(r => clean_(r[iId]) !== '')) throw new Error('raw_v2 khaali hai.');

  const wkKey = v => (v instanceof Date) ? Utilities.formatDate(v, 'Asia/Kolkata', 'yyyy-MM-dd') : clean_(v);
  const iWeek = idx['Week (Mon)'];
  // 22-Dec: raw_v2 row 15001 has the last-week header text "Week (Mon)". As text it sorts after any date,
  //   so it was picked as the current week. Only real dates (yyyy-MM-dd) count now.
  const curWeek = rows.map(r => wkKey(r[iWeek])).filter(k => /^\d{4}-\d{2}-\d{2}$/.test(k)).sort().pop();
  const refreshTime = clean_(source.getRange(CFG.SRC_FIRST_ROW, 2).getDisplayValue()); // raw_v2!B4
  return { idx, rows, curWeek, refreshTime, refreshDate: refreshTime.slice(0, 10), wkKey };
}

function mapSourceRow_(src, row) {
  const idx = src.idx;
  return DEST_MAP.map(name => {
    if (name === null) return '';
    if (name === '__REFRESH_DATE__') return src.refreshDate;
    if (name === '__ZERO_DP__') {
      const b = clean_(row[idx[CFG.ZERO_DP_SRC]]);
      return b === '0 Deposit' ? CFG.ZERO_DP_YES : (b === '' || b === 'Unknown' || b === 'NaN' ? '' : 'No');
    }
    if (name === '__CRITICAL_EOD__') return clean_(row[idx['Risk - That Day (EOD)']]) === 'Yes' ? 'Critical_Risk' : '';
    const v = row[idx[name]];
    return (v === 'NaN' || v === 'NaT') ? '' : v;
  });
}

function syncCity_(src, link, tabName, city) {
  const dest = SpreadsheetApp.openByUrl(link).getSheetByName(tabName);
  if (!dest) throw new Error(`${tabName} tab nahi mila`);

  const d3 = clean_(dest.getRange(3, 4).getValue());
  const FIRST_DATA_ROW = (d3 === '' || /^ET[A-Z]*\d/i.test(d3)) ? 3 : 4;
  const DEST_D_TO_REMARK_END = (CFG.DEST_DATA_COLS - 3) + CFG.REMARK_COLS; // D:CF = 81 cols

  // Purana agent input (BV:CF) Employee ID se
  const oldCount = Math.max(0, dest.getLastRow() - FIRST_DATA_ROW + 1);
  const remarksById = new Map();
  if (oldCount > 0) {
    const ids = dest.getRange(FIRST_DATA_ROW, 4, oldCount, 1).getValues();
    const remarks = dest.getRange(FIRST_DATA_ROW, CFG.REMARK_START_COL, oldCount, CFG.REMARK_COLS).getValues();
    ids.forEach((r, k) => {
      const id = clean_(r[0]);
      if (!id) return;
      const combined = remarksById.get(id) || Array(CFG.REMARK_COLS).fill('');
      for (let c = 0; c < CFG.REMARK_COLS; c++) if (clean_(remarks[k][c]) !== '') combined[c] = remarks[k][c];
      remarksById.set(id, combined);
    });
  }

  // Is city ka current week, Rank in City se sort
  const idx = src.idx, iId = idx['Employee ID'], iWeek = idx['Week (Mon)'], iCity = idx['City'], iRank = idx['Rank in City'];
  const picked = src.rows
    .filter(r => src.wkKey(r[iWeek]) === src.curWeek && clean_(r[iCity]).toLowerCase() === city && clean_(r[iId]) !== '')
    .sort((a, b) => (Number(a[iRank]) || 0) - (Number(b[iRank]) || 0));
  if (!picked.length) throw new Error(`raw_v2 me "${city}" ki current week (${src.curWeek}) ki koi row nahi. Kuch nahi likha.`);

  const zeroPos = DEST_MAP.indexOf('__ZERO_DP__') - 3;
  const dataAB = [], dataDToCF = [], seen = new Set();
  picked.forEach(r => {
    const id = clean_(r[iId]);
    if (seen.has(id)) return;
    seen.add(id);
    const mapped = mapSourceRow_(src, r);
    dataAB.push(mapped.slice(0, 2));                                               // A:B
    dataDToCF.push([...mapped.slice(3), ...(remarksById.get(id) || Array(CFG.REMARK_COLS).fill(''))]); // D:BU + BV:CF
  });
  const zeroDp = dataDToCF.filter(r => r[zeroPos] === CFG.ZERO_DP_YES).length;

  const rowsToWrite = Math.max(oldCount, dataAB.length);
  const neededRows = FIRST_DATA_ROW + rowsToWrite - 1;
  if (dest.getMaxRows() < neededRows) dest.insertRowsAfter(dest.getMaxRows(), neededRows - dest.getMaxRows());
  if (dest.getMaxColumns() < CFG.LAST_OUTPUT_COL) dest.insertColumnsAfter(dest.getMaxColumns(), CFG.LAST_OUTPUT_COL - dest.getMaxColumns());
  while (dataAB.length < rowsToWrite) {           // purani extra rows blank; C untouched
    dataAB.push(['', '']);
    dataDToCF.push(Array(DEST_D_TO_REMARK_END).fill(''));
  }
  dest.getRange(FIRST_DATA_ROW, 1, rowsToWrite, 2).setValues(dataAB);
  dest.getRange(FIRST_DATA_ROW, 4, rowsToWrite, DEST_D_TO_REMARK_END).setValues(dataDToCF);
  return { ids: seen.size, zeroDp };
}
