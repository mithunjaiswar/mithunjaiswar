import { sql } from './_lib.js';
import { accessToken, folderId, driveConfigured } from './_drive.js';

/**
 * The central Google Sheet: every call, agent-wise, appended as it arrives.
 *
 * It uses the same Google connection as the call recordings (see _drive.js), so
 * nothing new has to be set up beyond turning on the Google Sheets API in that
 * Google Cloud project. The sheet is created inside the recordings folder.
 *
 * Postgres stays the source of truth. calls.sheet_synced_at marks what has been
 * copied, so a failed or skipped sync just leaves rows for the next one: the
 * sheet catches up, it never loses a row. A lease in app_settings makes sure
 * only one sync appends at a time, which keeps rows from being written twice
 * and keeps us far below the Sheets API write quota.
 *
 * Tabs:
 *   Agent Summary  formulas only: totals and outcomes per Agent ID, always current
 *   Daily          formula only: calls per day per agent, by outcome
 *   Calls          one row per call, appended by the backend. Do not sort or edit
 *                  rows here by hand; filter views are fine.
 */
const API = 'https://sheets.googleapis.com/v4/spreadsheets';
const BATCH = 500;
const LEASE_MS = 60 * 1000;
/** Pause between automatic syncs, so 86 phones uploading do not mean 86 appends. */
const COOLDOWN_MS = 15 * 1000;

export const CALL_COLUMNS = [
  'date', 'datetime', 'agent_id', 'agent_name', 'my_number', 'sim_slot',
  'contact_name', 'phone_number', 'call_type', 'call_category',
  'call_duration_sec', 'duration_hms', 'tracked', 'uploaded_at', 'call_key',
];

// --------------------------------------------------------------- settings

async function getSetting(key) {
  const rows = await sql`select value from app_settings where key = ${key}`;
  if (!rows.length) return null;
  try {
    return JSON.parse(rows[0].value);
  } catch {
    return null;
  }
}

async function putSetting(key, value) {
  await sql`
    insert into app_settings (key, value) values (${key}, ${JSON.stringify(value)})
    on conflict (key) do update set value = excluded.value, updated_at = now()`;
}

export async function sheetInfo() {
  return getSetting('sheet');
}

/** Takes the lease if no sync is running. Returns false when one is. */
async function takeLease() {
  const until = new Date(Date.now() + LEASE_MS).toISOString();
  const rows = await sql`
    insert into app_settings (key, value) values ('sheet_lease', ${until})
    on conflict (key) do update set value = excluded.value, updated_at = now()
     where app_settings.value::timestamptz < now()
    returning key`;
  return rows.length > 0;
}

/** True while the pause after the last automatic sync is still running. */
async function coolingDown() {
  const rows = await sql`
    select 1 from app_settings where key = 'sheet_cooldown' and value::timestamptz > now()`;
  return rows.length > 0;
}

async function releaseLease() {
  const cool = new Date(Date.now() + COOLDOWN_MS).toISOString();
  await sql`update app_settings set value = now()::text, updated_at = now() where key = 'sheet_lease'`;
  await sql`
    insert into app_settings (key, value) values ('sheet_cooldown', ${cool})
    on conflict (key) do update set value = excluded.value, updated_at = now()`;
}

// ------------------------------------------------------------- Google API

async function google(method, url, body) {
  const token = await accessToken();
  const r = await fetch(url, {
    method,
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    const e = new Error(sheetsError(r.status, j));
    e.status = r.status;
    throw e;
  }
  return j;
}

/** Turns Google's error into a sentence an admin can act on. */
function sheetsError(status, j) {
  const err = (j && j.error) || {};
  const text = String(err.message || '');
  if (status === 403 && /has not been used|is disabled|SERVICE_DISABLED/i.test(text + JSON.stringify(err.details || ''))) {
    return 'The Google Sheets API is turned off for this Google Cloud project. Turn it on (APIs & Services > Library > Google Sheets API > Enable), wait a minute, then try again.';
  }
  if (status === 404) return 'The sheet was not found. It may have been deleted: create a new one from the admin page.';
  if (status === 429) return 'Google is rate limiting the sheet. It will catch up on the next sync.';
  return `Google Sheets error ${status}${text ? `: ${text}` : ''}`;
}

// ------------------------------------------------------------- formatting

/** Days since 1899-12-30, the serial number Sheets uses for dates. */
function serial(wallClock) {
  // The phone's own local time, kept as text in calls.call_local. Reading it as
  // UTC keeps the wall clock exactly as the agent saw it.
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?/.exec(String(wallClock || ''));
  if (!m) return '';
  const ms = Date.UTC(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0));
  return Math.round((ms / 86400000 + 25569) * 1e6) / 1e6;
}

export function toSheetRow(r) {
  return [
    serial(r.date),
    serial(r.datetime || r.date),
    r.agent_id || '',
    r.agent_name || '',
    r.my_number || '',
    r.sim_slot || '',
    r.contact_name || '',
    r.phone_number || '',
    r.call_type || '',
    r.call_category || '',
    Number(r.call_duration) || 0,
    r.duration_hms || '',
    r.tracked ? 'yes' : 'no',
    r.uploaded_at ? new Date(r.uploaded_at).toISOString().replace('T', ' ').slice(0, 19) + ' UTC' : '',
    r.call_key || '',
  ];
}

// The Agent Summary tab. One header row, then one array formula per column, so
// a new agent shows up on their own the moment their first call is appended.
// Calls columns: A date, B datetime, C agent_id, D agent_name, I call_type,
// K call_duration_sec.
//
// Whole-column references only (Calls!C:C, never Calls!C2:C): Sheets moves a
// reference like C2:C down when rows are inserted above it, which left every
// formula pointing at an empty range once the first batch went in.
const SUMMARY = [
  ['Agent ID', '=SORT(UNIQUE(FILTER(Calls!C:C, Calls!C:C<>"", Calls!C:C<>"agent_id")))'],
  ['Agent name', '=ARRAYFORMULA(IF(A2:A="",, IFERROR(VLOOKUP(A2:A, Calls!C:D, 2, FALSE), "")))'],
  ['Total calls', '=ARRAYFORMULA(IF(A2:A="",, COUNTIF(Calls!C:C, A2:A)))'],
  ['Connected', '=ARRAYFORMULA(IF(A2:A="",, COUNTIFS(Calls!C:C, A2:A, Calls!I:I, "connected")))'],
  ['Hang-up (no talk time)', '=ARRAYFORMULA(IF(A2:A="",, C2:C - D2:D))'],
  ['Not answered (dialled)', '=ARRAYFORMULA(IF(A2:A="",, COUNTIFS(Calls!C:C, A2:A, Calls!I:I, "outgoing")))'],
  ['Missed', '=ARRAYFORMULA(IF(A2:A="",, COUNTIFS(Calls!C:C, A2:A, Calls!I:I, "missed")))'],
  ['Rejected', '=ARRAYFORMULA(IF(A2:A="",, COUNTIFS(Calls!C:C, A2:A, Calls!I:I, "rejected")))'],
  ['Incoming, no talk', '=ARRAYFORMULA(IF(A2:A="",, COUNTIFS(Calls!C:C, A2:A, Calls!I:I, "incoming")))'],
  ['Connect rate', '=ARRAYFORMULA(IF(A2:A="",, IFERROR(D2:D / C2:C, 0)))'],
  ['Talk time', '=ARRAYFORMULA(IF(A2:A="",, SUMIF(Calls!C:C, A2:A, Calls!K:K) / 86400))'],
  ['Today calls', '=ARRAYFORMULA(IF(A2:A="",, COUNTIFS(Calls!C:C, A2:A, Calls!A:A, TODAY())))'],
  ['Today connected', '=ARRAYFORMULA(IF(A2:A="",, COUNTIFS(Calls!C:C, A2:A, Calls!A:A, TODAY(), Calls!I:I, "connected")))'],
  ['Last 7 days calls', '=ARRAYFORMULA(IF(A2:A="",, COUNTIFS(Calls!C:C, A2:A, Calls!A:A, ">="&(TODAY()-6))))'],
  ['Last 7 days connected', '=ARRAYFORMULA(IF(A2:A="",, COUNTIFS(Calls!C:C, A2:A, Calls!A:A, ">="&(TODAY()-6), Calls!I:I, "connected")))'],
  // MAXIFS does not spread inside ARRAYFORMULA, so: newest first, take the first match.
  ['Last call', '=ARRAYFORMULA(IF(A2:A="",, IFERROR(VLOOKUP(A2:A, SORT(FILTER({Calls!C:C, Calls!B:B}, ISNUMBER(Calls!B:B)), 2, FALSE), 2, FALSE), "")))'],
];

const DAILY = '=QUERY(Calls!A:I, "select A, C, D, count(A) where A is not null group by A, C, D pivot I order by A desc format A \'yyyy-mm-dd\'", 1)';

// ---------------------------------------------------------------- create

/**
 * Makes the spreadsheet in the recordings folder and lays out its tabs. With
 * reset, every call is queued again so the new sheet gets the full history.
 */
export async function createSheet(title) {
  if (!(await driveConfigured())) {
    const e = new Error('Connect Google Drive first: the sheet uses the same Google account.');
    e.status = 400;
    throw e;
  }
  const parent = await folderId();
  const file = await google('POST',
    'https://www.googleapis.com/drive/v3/files?supportsAllDrives=true&fields=id',
    {
      name: title || 'Call Tracking – Agent wise',
      mimeType: 'application/vnd.google-apps.spreadsheet',
      parents: parent ? [parent] : undefined,
    });
  const id = file.id;

  const meta = await google('GET', `${API}/${id}?fields=sheets.properties`);
  const first = meta.sheets[0].properties.sheetId;
  const CALLS = 1001;
  const DAILY_ID = 1002;
  const n = CALL_COLUMNS.length;

  const header = (sheetId, cols) => ({
    repeatCell: {
      range: { sheetId, startRowIndex: 0, endRowIndex: 1, startColumnIndex: 0, endColumnIndex: cols },
      cell: { userEnteredFormat: { textFormat: { bold: true }, backgroundColor: { red: 0.88, green: 0.95, blue: 1 } } },
      fields: 'userEnteredFormat(textFormat,backgroundColor)',
    },
  });
  const numberFormat = (sheetId, col, type, pattern, cols = 1) => ({
    repeatCell: {
      range: { sheetId, startRowIndex: 1, startColumnIndex: col, endColumnIndex: col + cols },
      cell: { userEnteredFormat: { numberFormat: { type, pattern } } },
      fields: 'userEnteredFormat.numberFormat',
    },
  });

  await google('POST', `${API}/${id}:batchUpdate`, {
    requests: [
      // TODAY() in the formulas has to be India's day, not GMT's.
      { updateSpreadsheetProperties: { properties: { timeZone: 'Asia/Kolkata' }, fields: 'timeZone' } },
      { updateSheetProperties: { properties: { sheetId: first, title: 'Agent Summary', gridProperties: { frozenRowCount: 1 } }, fields: 'title,gridProperties.frozenRowCount' } },
      { addSheet: { properties: { sheetId: DAILY_ID, title: 'Daily', index: 1, gridProperties: { frozenRowCount: 1 } } } },
      { addSheet: { properties: { sheetId: CALLS, title: 'Calls', index: 2, gridProperties: { frozenRowCount: 1, columnCount: n } } } },
      header(first, SUMMARY.length),
      header(DAILY_ID, 13),
      header(CALLS, n),
      numberFormat(CALLS, 0, 'DATE', 'yyyy-mm-dd'),
      numberFormat(CALLS, 1, 'DATE_TIME', 'yyyy-mm-dd hh:mm:ss'),
      numberFormat(first, 9, 'PERCENT', '0%'),
      numberFormat(first, 10, 'TIME', '[h]:mm:ss'),
      numberFormat(first, 15, 'DATE_TIME', 'dd mmm yyyy hh:mm'),
      numberFormat(DAILY_ID, 0, 'DATE', 'yyyy-mm-dd'),
    ],
  });

  await google('POST', `${API}/${id}/values:batchUpdate`, {
    valueInputOption: 'USER_ENTERED',
    data: [
      { range: 'Calls!A1', values: [CALL_COLUMNS] },
      { range: 'Agent Summary!A1', values: [SUMMARY.map((c) => c[0]), SUMMARY.map((c) => c[1])] },
      { range: 'Daily!A1', values: [[DAILY]] },
    ],
  });

  const info = {
    id,
    url: `https://docs.google.com/spreadsheets/d/${id}/edit`,
    created_at: new Date().toISOString(),
    last_sync_at: null,
    last_error: null,
  };
  // Queue the whole history for the new sheet.
  await sql`update calls set sheet_synced_at = null where sheet_synced_at is not null`;
  await putSetting('sheet', info);
  await sql`delete from app_settings where key in ('sheet_lease', 'sheet_cooldown')`;
  return info;
}

// ------------------------------------------------------------------ sync

export async function pendingCount() {
  const rows = await sql`select count(*)::int as n from calls where sheet_synced_at is null`;
  return rows[0].n;
}

/**
 * Appends calls that are not in the sheet yet, oldest first, for up to budgetMs.
 * Safe to call from every upload: it does nothing when no sheet exists, when
 * another sync is running, or (unless force, for the admin's Sync now button)
 * within the short cooldown after the last one.
 *
 * @returns {{ran:boolean, appended:number, pending?:number, error?:string}}
 */
export async function syncSheet({ budgetMs = 8000, force = false } = {}) {
  const info = await sheetInfo();
  if (!info || !info.id) return { ran: false, appended: 0, reason: 'no_sheet' };
  if (!force && (await coolingDown())) return { ran: false, appended: 0, reason: 'cooldown' };
  if (!(await takeLease())) return { ran: false, appended: 0, reason: 'busy' };

  const started = Date.now();
  let appended = 0;
  let error = null;
  try {
    while (Date.now() - started < budgetMs) {
      const rows = await sql`
        select c.id, to_char(c.call_date, 'YYYY-MM-DD') as date,
               coalesce(c.call_local, to_char(c.call_at, 'YYYY-MM-DD HH24:MI:SS')) as datetime,
               coalesce(nullif(u.agent_id, ''), nullif(c.my_id, ''), u.email) as agent_id,
               coalesce(nullif(u.name, ''), c.my_name) as agent_name,
               c.my_number, c.sim_slot, c.contact_name, c.phone_number, c.call_type,
               c.call_category, c.call_duration, c.duration_hms, c.tracked,
               c.uploaded_at, c.call_key
          from calls c
          join users u on u.id = c.user_id
         where c.sheet_synced_at is null
         order by c.id
         limit ${BATCH}`;
      if (!rows.length) break;
      await google('POST',
        `${API}/${info.id}/values/${encodeURIComponent('Calls!A1')}:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS`,
        { values: rows.map(toSheetRow) });
      const ids = rows.map((r) => Number(r.id));
      await sql`update calls set sheet_synced_at = now() where id = any(${ids}::bigint[])`;
      appended += rows.length;
      if (rows.length < BATCH) break;
    }
  } catch (e) {
    error = e.message || String(e);
    console.error('sheet sync failed', e);
  } finally {
    try {
      await releaseLease();
      await putSetting('sheet', {
        ...info,
        last_sync_at: appended || !error ? new Date().toISOString() : info.last_sync_at,
        last_error: error,
      });
    } catch (e) {
      console.error('sheet bookkeeping failed', e);
    }
  }
  return error ? { ran: true, appended, error } : { ran: true, appended };
}
