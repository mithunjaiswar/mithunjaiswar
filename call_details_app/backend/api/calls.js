import {
  sql, json, readJson, authenticate, methodNotAllowed, ensureSchema,
} from './_lib.js';
import { syncSheet } from './_sheets.js';

const MAX_ROWS = 1000;
const TYPES = new Set(['connected', 'incoming', 'outgoing', 'missed', 'rejected']);
const CATEGORIES = new Set(['incoming', 'outgoing']);
const SLOTS = new Set(['primary', 'secondary', '']);

const COLUMNS = ['date', 'datetime', 'my_name', 'my_number', 'my_id', 'sim_slot',
  'sim_name', 'contact_name', 'phone_number', 'call_type', 'call_category',
  'call_duration', 'duration_hms', 'tracked', 'recording_url',
  'disposition', 'promise_date', 'paid_amount', 'right_number'];

function str(v, max = 200) {
  return v === null || v === undefined ? '' : String(v).slice(0, max);
}

/** Rejects a row rather than storing something the reports cannot rely on. */
function validate(r) {
  if (!r || typeof r !== 'object') return 'not an object';
  if (!str(r.call_key)) return 'missing call_key';
  if (!Number.isFinite(Number(r.epoch_ms))) return 'bad epoch_ms';
  if (!str(r.phone_number)) return 'missing phone_number';
  if (!TYPES.has(str(r.call_type))) return `bad call_type: ${str(r.call_type)}`;
  if (!CATEGORIES.has(str(r.call_category))) return `bad call_category: ${str(r.call_category)}`;
  if (!SLOTS.has(str(r.sim_slot))) return `bad sim_slot: ${str(r.sim_slot)}`;
  const d = Number(r.call_duration);
  if (!Number.isFinite(d) || d < 0) return 'bad call_duration';
  return null;
}

async function post(req, res, user) {
  const body = await readJson(req);
  if (!body) return json(res, 400, { error: 'bad_json' });

  const rows = Array.isArray(body.rows) ? body.rows : null;
  if (!rows) return json(res, 400, { error: 'missing_rows' });
  if (rows.length > MAX_ROWS) {
    return json(res, 413, { error: 'too_many_rows', max: MAX_ROWS });
  }
  if (!rows.length) return json(res, 200, { accepted: 0, rejected: 0, errors: [] });

  const errors = [];
  const clean = [];
  rows.forEach((r, i) => {
    const problem = validate(r);
    if (problem) {
      if (errors.length < 10) errors.push({ index: i, problem });
      return;
    }
    clean.push(r);
  });

  let accepted = 0;
  for (const r of clean) {
    const at = new Date(Number(r.epoch_ms));
    try {
      await sql`
        insert into calls (user_id, call_key, call_at, call_date, call_local, my_name,
                           my_number, my_id, sim_slot, sim_name, contact_name,
                           phone_number, call_type, call_category, call_duration,
                           duration_hms, tracked)
        values (${user.id}, ${str(r.call_key, 80)}, ${at.toISOString()},
                ${str(r.date, 10)}, ${str(r.datetime, 25)},
                ${str(r.my_name)}, ${str(r.my_number, 40)},
                ${str(r.my_id, 80)}, ${str(r.sim_slot, 20)}, ${str(r.sim_name, 80)},
                ${str(r.contact_name)}, ${str(r.phone_number, 40)},
                ${str(r.call_type, 20)}, ${str(r.call_category, 20)},
                ${Math.trunc(Number(r.call_duration))}, ${str(r.duration_hms, 20)}, ${r.tracked === true})
        on conflict (call_key) do update set
          tracked      = calls.tracked or excluded.tracked,
          my_name      = excluded.my_name,
          my_number    = excluded.my_number,
          my_id        = excluded.my_id,
          sim_slot     = excluded.sim_slot,
          sim_name     = excluded.sim_name,
          contact_name = excluded.contact_name,
          call_local   = excluded.call_local,
          uploaded_at  = now()`;
      accepted += 1;
    } catch (e) {
      console.error('row failed', e);
      if (errors.length < 10) errors.push({ index: -1, problem: 'insert failed' });
    }
  }

  // Copy new calls to the Google Sheet. Never allowed to fail the upload: the
  // rows are already saved, and anything not copied now goes on the next sync.
  if (accepted) {
    try {
      await syncSheet({ budgetMs: 6000 });
    } catch (e) {
      console.error('sheet sync skipped', e);
    }
  }

  return json(res, 200, { accepted, rejected: rows.length - accepted, errors });
}

function toCsv(rows) {
  const esc = (v) => {
    const s = v === null || v === undefined ? '' : String(v);
    return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const lines = [COLUMNS.join(',')];
  for (const r of rows) lines.push(COLUMNS.map((c) => esc(r[c])).join(','));
  return lines.join('\r\n') + '\r\n';
}

async function get(req, res, user) {
  const url = new URL(req.url, 'http://localhost');
  const from = url.searchParams.get('from');
  const to = url.searchParams.get('to');
  const agent = url.searchParams.get('agent');
  const format = (url.searchParams.get('format') || 'json').toLowerCase();
  const limit = Math.min(Number(url.searchParams.get('limit') || 5000) || 5000, 20000);

  // An ordinary user only ever sees their own rows; an admin sees everyone's.
  const rows = await sql`
    select to_char(call_date, 'YYYY-MM-DD') as date,
           -- the phone's own wall clock, falling back to the instant in UTC for
           -- any row written before call_local existed
           coalesce(call_local, to_char(call_at, 'YYYY-MM-DD HH24:MI:SS')) as datetime,
           my_name, my_number, my_id, sim_slot, sim_name, contact_name,
           phone_number, call_type, call_category, call_duration, duration_hms,
           tracked,
           case when r.drive_file_id is not null
                then 'https://drive.google.com/file/d/' || r.drive_file_id || '/view'
                else '' end as recording_url,
           coalesce(d.disposition, '') as disposition,
           coalesce(to_char(d.promise_date, 'YYYY-MM-DD'), '') as promise_date,
           coalesce(d.amount::text, '') as paid_amount,
           coalesce(d.right_number, '') as right_number
      from calls
      left join recordings r using (call_key)
      left join dispositions d using (call_key)
     where (${user.is_admin} or calls.user_id = ${user.id})
       and (${from}::date is null or call_date >= ${from}::date)
       and (${to}::date   is null or call_date <= ${to}::date)
       and (${agent}::text is null or my_id ilike ${'%' + (agent || '') + '%'})
     order by call_at desc
     limit ${limit}`;

  if (format === 'csv') {
    res.setHeader('Content-Type', 'text/csv; charset=utf-8');
    res.setHeader('Content-Disposition', 'attachment; filename="call_logs.csv"');
    return res.status(200).send(toCsv(rows));
  }
  return json(res, 200, { count: rows.length, rows });
}

export default async function handler(req, res) {
  const user = await authenticate(req);
  if (!user) {
    return json(res, 401, { error: 'unauthorised', message: 'Sign in again.' });
  }
  try {
    await ensureSchema();
    if (req.method === 'POST') return await post(req, res, user);
    if (req.method === 'GET') return await get(req, res, user);
    return methodNotAllowed(res, ['GET', 'POST']);
  } catch (e) {
    console.error('calls failed', e);
    return json(res, 500, { error: 'server_error' });
  }
}
