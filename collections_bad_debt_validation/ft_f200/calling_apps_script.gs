/**
 * FT / F200 calling sheet - daily refresh + night save to Calling_Log.
 * Paste in: calling sheet > Extensions > Apps Script.
 * Run setupTriggers() once.
 *
 * morningRefresh (around 9:30 IST): Vinay's 2 tabs -> Calling_Alloted / Calling_Not_Alloted
 *   (writes A:D, N, U; clears old remarks R:T). Saves yesterday's list first if the night save was missed.
 * nightSave (around 00:30 IST): copies the day's rows of both calling tabs (A:V, values) to the end of Calling_Log.
 */

const CFG = {
  SRC_ID: '1CRSpTDDxA_gssUZkCiyQmVYrO9nvpoDEOFySz7EYX-M', // Vinay tracker
  PAIRS: [
    { src: 'Calling_Pending_Alloted', tab: 'Calling_Alloted' },
    { src: 'Calling_Pending_Not_Alloted', tab: 'Calling_Not_Alloted' }
  ],
  LOG: 'Calling_Log',
  LOG_COLS: 22, // A:V (W/X in log are formulas, do not overwrite)
  TZ: 'Asia/Kolkata'
};

function onOpen() {
  SpreadsheetApp.getUi().createMenu('FT Calling')
    .addItem('Refresh today list', 'morningRefresh')
    .addItem('Save list to Calling_Log', 'nightSave')
    .addToUi();
}

function setupTriggers() {
  ScriptApp.getProjectTriggers().forEach(t => {
    const f = t.getHandlerFunction();
    if (f === 'morningRefresh' || f === 'nightSave') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('morningRefresh').timeBased().inTimezone(CFG.TZ).everyDays(1).atHour(9).nearMinute(30).create();
  ScriptApp.newTrigger('nightSave').timeBased().inTimezone(CFG.TZ).everyDays(1).atHour(0).nearMinute(30).create();
}

function morningRefresh() {
  const lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    saveToLog_();
    const today = today_();
    const ss = SpreadsheetApp.getActive();
    const src = SpreadsheetApp.openById(CFG.SRC_ID);
    CFG.PAIRS.forEach(p => {
      const s = src.getSheetByName(p.src);
      const last = s.getLastRow();
      const rows = last < 2 ? [] : s.getRange(2, 1, last - 1, 5).getValues().filter(r => r[1] !== '');
      const t = ss.getSheetByName(p.tab);
      if (rows.length + 1 > t.getMaxRows()) t.insertRowsAfter(t.getMaxRows(), rows.length + 1 - t.getMaxRows());
      const end = t.getMaxRows();
      t.getRangeList(['A2:D' + end, 'N2:N' + end, 'R2:U' + end]).clearContent();
      if (!rows.length) return;
      t.getRange(2, 1, rows.length, 4).setValues(rows.map(r => r.slice(0, 4)));
      t.getRange(2, 14, rows.length, 1).setValues(rows.map(r => [r[4]]));
      const u = t.getRange(2, 21, rows.length, 1);
      u.setNumberFormat('@');
      u.setValues(rows.map(() => [today]));
    });
  } finally {
    lock.releaseLock();
  }
}

function nightSave() {
  const lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    saveToLog_();
  } finally {
    lock.releaseLock();
  }
}

function saveToLog_() {
  const ss = SpreadsheetApp.getActive();
  const log = ss.getSheetByName(CFG.LOG);
  const today = today_();
  let logLast = lastRow_(log, 2);
  const logUV = logLast < 2 ? [] : log.getRange(2, 21, logLast - 1, 2).getDisplayValues();
  CFG.PAIRS.forEach(p => {
    const t = ss.getSheetByName(p.tab);
    const last = lastRow_(t, 2);
    if (last < 2) return;
    const date = t.getRange('U2').getDisplayValue();
    const type = t.getRange('V2').getDisplayValue();
    if (!date || date === today) return; // aaj ki list abhi chal rahi hai
    if (logUV.some(r => r[0] === date && r[1] === type)) return; // pehle se save hai
    const data = t.getRange(2, 1, last - 1, CFG.LOG_COLS).getValues();
    const need = logLast + data.length;
    if (need > log.getMaxRows()) log.insertRowsAfter(log.getMaxRows(), need - log.getMaxRows());
    log.getRange(logLast + 1, 21, data.length, 1).setNumberFormat('@');
    log.getRange(logLast + 1, 1, data.length, CFG.LOG_COLS).setValues(data);
    logLast = need;
  });
}

function lastRow_(sh, col) {
  const v = sh.getRange(1, col, sh.getMaxRows(), 1).getValues();
  for (let i = v.length - 1; i >= 0; i--) if (v[i][0] !== '') return i + 1;
  return 0;
}

function today_() {
  return Utilities.formatDate(new Date(), CFG.TZ, 'yyyy-MM-dd');
}
