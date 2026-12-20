import {
  sql, json, readJson, authenticate, methodNotAllowed, ensureSchema, phoneDigits,
} from './_lib.js';
import { checkDisposition } from './dispositions.js';

/**
 * "Call from the desktop" (v5.4). The desktop page asks for a call, the agent's
 * own phone picks the request up and places it from its SIM, then reports how
 * it went. The call always rings out of the signed-in agent's own phone.
 *
 * Desktop:
 *   POST {action:'call', lead_id | phone, name?}  -> {id}
 *   GET  ?id=N                                    -> the request and how far it got
 *   POST {action:'cancel', id}
 *   POST {action:'dispo', id, disposition, promise_date?, amount?, right_number?}
 * Phone:
 *   GET  ?next=1                                  -> {request | null, poll_ms}
 *   POST {action:'result', id, ok, call_key?, connected?, duration_sec?, message?}
 */

/** A request the phone has not picked up by then is dropped. */
const PICK_WITHIN_S = 90;
/** How often the phone asks, while the desktop page is open and while it is not. */
const FAST_MS = 3000;
const SLOW_MS = 60000;

function view(r) {
  if (!r) return null;
  return {
    id: Number(r.id),
    lead_id: r.lead_id == null ? null : Number(r.lead_id),
    phone: r.phone,
    name: r.name || '',
    status: r.status,
    message: r.message || '',
    call_key: r.call_key || null,
    connected: r.connected,
    duration_sec: r.duration_sec,
    disposition: r.disposition || null,
    created_at: r.created_at ? new Date(r.created_at).toISOString() : null,
  };
}

async function expireOld(uid) {
  await sql`
    update call_requests set status = 'expired', message = 'Phone did not pick it up in time.'
     where user_id = ${uid} and status = 'pending'
       and created_at < now() - make_interval(secs => ${PICK_WITHIN_S})`;
}

async function ask(res, me, b) {
  let phone = phoneDigits(b.phone);
  let name = String(b.name || '').trim().slice(0, 120) || null;
  let leadId = null;
  if (b.lead_id != null) {
    const rows = await sql`select id, phone, name from leads where id = ${Number(b.lead_id) || 0}
                            and user_id = ${me.id}`;
    if (!rows.length) return json(res, 404, { error: 'lead_not_found' });
    leadId = rows[0].id;
    phone = rows[0].phone;
    name = rows[0].name;
  }
  if (!phone) return json(res, 400, { error: 'bad_phone', message: 'Enter a 10 digit mobile number.' });
  await sql`update users set desktop_seen_at = now() where id = ${me.id}`;
  // One call at a time: anything still waiting is replaced by the new one.
  await sql`update call_requests set status = 'cancelled', message = 'Replaced by a newer call.'
             where user_id = ${me.id} and status = 'pending'`;
  const rows = await sql`
    insert into call_requests (user_id, lead_id, phone, name)
    values (${me.id}, ${leadId}, ${phone}, ${name}) returning id`;
  return json(res, 200, { ok: true, id: Number(rows[0].id) });
}

async function status(res, me, id) {
  await expireOld(me.id);
  await sql`update users set desktop_seen_at = now() where id = ${me.id}`;
  const rows = await sql`
    select r.*, d.disposition
      from call_requests r
      left join dispositions d on d.call_key = coalesce(r.call_key, 'dial:' || r.id)
     where r.id = ${id} and r.user_id = ${me.id}`;
  if (!rows.length) return json(res, 404, { error: 'not_found' });
  return json(res, 200, { request: view(rows[0]) });
}

async function next(res, me) {
  await expireOld(me.id);
  const rows = await sql`
    update call_requests set status = 'dialing', picked_at = now()
     where id = (select id from call_requests
                  where user_id = ${me.id} and status = 'pending'
                  order by id desc limit 1)
       and status = 'pending'
    returning *`;
  const u = await sql`
    select desktop_seen_at > now() - interval '2 minutes' as open from users where id = ${me.id}`;
  const open = !!(u[0] && u[0].open);
  return json(res, 200, { request: view(rows[0]), poll_ms: open ? FAST_MS : SLOW_MS, desktop_open: open });
}

async function result(res, me, b) {
  const id = Number(b.id) || 0;
  const ok = b.ok !== false;
  const key = ok && b.call_key ? String(b.call_key).slice(0, 80) : null;
  const dur = Number.isFinite(Number(b.duration_sec)) ? Math.max(0, Math.round(Number(b.duration_sec))) : null;
  const connected = ok ? !!b.connected : null;
  const rows = await sql`
    update call_requests set status = ${ok ? 'done' : 'failed'},
           message = ${String(b.message || '').slice(0, 200) || null},
           call_key = ${key}, connected = ${connected}, duration_sec = ${dur}, done_at = now()
     where id = ${id} and user_id = ${me.id} and status in ('dialing', 'pending')
    returning lead_id`;
  if (!rows.length) return json(res, 404, { error: 'not_found' });
  if (ok && rows[0].lead_id != null) {
    await sql`update leads set last_call_at = now(), calls_count = calls_count + 1,
                     last_disposition = case when ${connected} then last_disposition else 'No answer' end,
                     updated_at = now()
               where id = ${rows[0].lead_id}`;
  }
  return json(res, 200, { ok: true });
}

function summary(d) {
  if (d.code === 'will_pay') return `${d.label} on ${d.date}`;
  if (d.code === 'partial') return `${d.label} ₹${d.amount}`;
  if (d.code === 'wrong_number' && d.right) return `${d.label} (right: ${d.right})`;
  return d.label;
}

async function dispo(res, me, b) {
  const id = Number(b.id) || 0;
  const d = checkDisposition(b);
  if (d.error) return json(res, 400, { error: d.error });
  const rows = await sql`select lead_id, call_key from call_requests where id = ${id} and user_id = ${me.id}`;
  if (!rows.length) return json(res, 404, { error: 'not_found' });
  const key = rows[0].call_key || `dial:${id}`;
  const owner = await sql`
    select user_id from calls where call_key = ${key}
    union all select user_id from dispositions where call_key = ${key}`;
  if (owner.some((o) => o.user_id !== me.id)) return json(res, 403, { error: 'not_your_call' });
  await sql`
    insert into dispositions (call_key, user_id, disposition, promise_date, amount, right_number)
    values (${key}, ${me.id}, ${d.label}, ${d.date}, ${d.amount}, ${d.right})
    on conflict (call_key) do update set
      disposition = excluded.disposition, promise_date = excluded.promise_date,
      amount = excluded.amount, right_number = excluded.right_number, updated_at = now()`;
  if (rows[0].lead_id != null) {
    await sql`update leads set last_disposition = ${summary(d)},
                     follow_up = case when ${d.date}::date is not null then ${d.date}::date else follow_up end,
                     updated_at = now()
               where id = ${rows[0].lead_id}`;
  }
  return json(res, 200, { ok: true });
}

export default async function handler(req, res) {
  if (req.method !== 'GET' && req.method !== 'POST') return methodNotAllowed(res, ['GET', 'POST']);
  const me = await authenticate(req);
  if (!me) return json(res, 401, { error: 'unauthorised', message: 'Sign in again.' });
  try {
    await ensureSchema();
    if (req.method === 'GET') {
      const url = new URL(req.url, 'http://localhost');
      if (url.searchParams.get('next')) return await next(res, me);
      const id = Number(url.searchParams.get('id'));
      if (!Number.isInteger(id) || id <= 0) return json(res, 400, { error: 'no_id' });
      return await status(res, me, id);
    }
    let b;
    try {
      b = (await readJson(req)) || {};
    } catch {
      return json(res, 400, { error: 'bad_json' });
    }
    if (b.action === 'call') return await ask(res, me, b);
    if (b.action === 'result') return await result(res, me, b);
    if (b.action === 'dispo') return await dispo(res, me, b);
    if (b.action === 'cancel') {
      await sql`update call_requests set status = 'cancelled', message = 'Cancelled on the desktop.'
                 where id = ${Number(b.id) || 0} and user_id = ${me.id} and status = 'pending'`;
      return json(res, 200, { ok: true });
    }
    return json(res, 400, { error: 'bad_action' });
  } catch (e) {
    console.error('dial failed', e);
    return json(res, 500, { error: 'server_error' });
  }
}
