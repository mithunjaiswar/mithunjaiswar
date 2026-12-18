import {
  sql, json, readJson, authenticate, methodNotAllowed, ensureSchema,
} from './_lib.js';
import { driveConfigured, startUpload, fileInFolder } from './_drive.js';

/**
 * Call recordings, stored on Google Drive.
 *
 *   POST /api/recordings {action:"start", call_key, file_name, mime, size}
 *        -> {upload_url}   the phone PUTs the audio there, straight to Drive
 *   POST /api/recordings {action:"done", call_key, file_id}
 *        -> links the Drive file to the call
 *   GET  /api/recordings?from=YYYY-MM-DD&to=YYYY-MM-DD
 *        -> recordings with Drive links (own, or everyone's for an admin)
 *
 * The call itself must already be uploaded, so every recording hangs off a row
 * in calls.
 */
const MAX_BYTES = 100 * 1024 * 1024;
const MIMES = new Set(['audio/mp4', 'audio/m4a', 'audio/x-m4a', 'audio/aac', 'audio/amr',
  'audio/3gpp', 'audio/mpeg', 'audio/ogg', 'audio/opus', 'audio/wav', 'audio/x-wav',
  'audio/webm', 'audio/flac', 'application/octet-stream']);

function safe(v, max) {
  return String(v || '').replace(/[^\w.\- ]+/g, '_').slice(0, max);
}

async function start(res, user, body) {
  if (!(await driveConfigured())) {
    return json(res, 503, { error: 'drive_not_setup', message: 'Recording storage is not set up yet.' });
  }
  const callKey = String(body.call_key || '').slice(0, 80);
  const size = Math.trunc(Number(body.size));
  const mime = MIMES.has(String(body.mime)) ? String(body.mime) : 'application/octet-stream';
  if (!callKey) return json(res, 400, { error: 'no_call_key' });
  if (!Number.isFinite(size) || size <= 0 || size > MAX_BYTES) {
    return json(res, 400, { error: 'bad_size', message: 'Recording is empty or too large.' });
  }

  const calls = await sql`
    select call_date, phone_number, my_id, to_char(call_at at time zone 'Asia/Kolkata', 'HH24MISS') as t
      from calls where call_key = ${callKey} and user_id = ${user.id}`;
  if (!calls.length) return json(res, 409, { error: 'call_not_uploaded' });
  const done = await sql`
    select 1 from recordings where call_key = ${callKey} and status = 'uploaded'`;
  if (done.length) return json(res, 200, { already: true });

  const c = calls[0];
  const ext = (String(body.file_name || '').match(/\.(\w{2,5})$/) || [, 'm4a'])[1];
  const day = c.call_date instanceof Date ? c.call_date.toISOString().slice(0, 10) : String(c.call_date).slice(0, 10);
  const name = `${day}_${c.t}_${safe(c.my_id || user.agent_id || user.email, 40)}_${safe(c.phone_number, 20)}_${callKey.slice(0, 8)}.${safe(ext, 5)}`;

  const uploadUrl = await startUpload(name, mime, size);
  await sql`
    insert into recordings (user_id, call_key, file_name, size_bytes, status)
    values (${user.id}, ${callKey}, ${name}, ${size}, 'started')
    on conflict (call_key) do update
      set file_name = excluded.file_name, size_bytes = excluded.size_bytes, status = 'started'`;
  return json(res, 200, { upload_url: uploadUrl, file_name: name });
}

async function done(res, user, body) {
  const callKey = String(body.call_key || '').slice(0, 80);
  const fileId = String(body.file_id || '').slice(0, 120);
  if (!callKey || !/^[\w-]+$/.test(fileId)) return json(res, 400, { error: 'bad_request' });
  if (!(await fileInFolder(fileId))) return json(res, 400, { error: 'file_not_found' });
  const rows = await sql`
    update recordings set drive_file_id = ${fileId}, status = 'uploaded', uploaded_at = now()
     where call_key = ${callKey} and user_id = ${user.id}
     returning id`;
  if (!rows.length) return json(res, 404, { error: 'not_started' });
  return json(res, 200, { ok: true });
}

async function list(req, res, user) {
  const url = new URL(req.url, 'http://localhost');
  const from = url.searchParams.get('from');
  const to = url.searchParams.get('to');
  const rows = await sql`
    select to_char(c.call_date, 'YYYY-MM-DD') as date, c.call_local as datetime,
           c.my_name, c.my_id, c.phone_number, c.call_type, c.call_duration,
           r.file_name, r.size_bytes, r.status,
           'https://drive.google.com/file/d/' || r.drive_file_id || '/view' as recording_url
      from recordings r join calls c using (call_key)
     where (${user.is_admin} or r.user_id = ${user.id})
       and r.drive_file_id is not null
       and (${from}::date is null or c.call_date >= ${from}::date)
       and (${to}::date   is null or c.call_date <= ${to}::date)
     order by c.call_at desc
     limit 5000`;
  return json(res, 200, { count: rows.length, rows });
}

export default async function handler(req, res) {
  const user = await authenticate(req);
  if (!user) return json(res, 401, { error: 'unauthorised', message: 'Sign in again.' });
  try {
    await ensureSchema();
    if (req.method === 'GET') return await list(req, res, user);
    if (req.method !== 'POST') return methodNotAllowed(res, ['GET', 'POST']);
    const body = await readJson(req);
    if (!body) return json(res, 400, { error: 'bad_json' });
    if (body.action === 'start') return await start(res, user, body);
    if (body.action === 'done') return await done(res, user, body);
    return json(res, 400, { error: 'bad_action' });
  } catch (e) {
    console.error('recordings failed', e);
    return json(res, 500, { error: 'server_error' });
  }
}
