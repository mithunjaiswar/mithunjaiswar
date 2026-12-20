import {
  sql, json, readJson, authenticate, methodNotAllowed, ensureSchema, phoneDigits,
} from './_lib.js';

/**
 * Leads for the desktop dashboard (v5.4). Signed in with the same token as the
 * app (mobile number + PIN on the desktop page).
 *
 *   GET  /api/leads?q=&agent=<user id>   the caller's leads; an admin may pass agent
 *   POST /api/leads {action:'save', id?, phone, name, city, pending_amount, notes, follow_up}
 *   POST /api/leads {action:'import', rows:[{phone, name, city, pending_amount, notes, follow_up, agent}]}
 *   POST /api/leads {action:'delete', id}
 *
 * On import an admin may put an agent's mobile number, agent id or email in
 * "agent" to give the lead to that agent; everyone else's rows are their own.
 */
const MAX_IMPORT = 3000;

function text(v, max) {
  const s = String(v == null ? '' : v).trim();
  return s ? s.slice(0, max) : null;
}

function amount(v) {
  if (v == null || v === '') return null;
  const n = Number(String(v).replace(/[₹,\s]/g, ''));
  return Number.isFinite(n) && n >= 0 && n <= 1e9 ? Math.round(n * 100) / 100 : null;
}

/** YYYY-MM-DD or DD-MM-YYYY / DD/MM/YYYY; anything else is dropped. */
export function day(v) {
  const s = String(v == null ? '' : v).trim();
  let m = s.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  let y; let mo; let d;
  if (m) {
    [, y, mo, d] = m;
  } else {
    m = s.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$/);
    if (!m) return null;
    [, d, mo, y] = m;
    d = d.padStart(2, '0');
    mo = mo.padStart(2, '0');
  }
  const iso = `${y}-${mo}-${d}`;
  const t = Date.parse(iso + 'T00:00:00Z');
  return Number.isNaN(t) || new Date(t).toISOString().slice(0, 10) !== iso ? null : iso;
}

export function cleanLead(r) {
  const phone = phoneDigits(r && r.phone);
  if (!phone) return null;
  return {
    phone,
    name: text(r.name, 120),
    city: text(r.city, 60),
    pending_amount: amount(r.pending_amount),
    notes: text(r.notes, 500),
    follow_up: day(r.follow_up),
    agent: text(r.agent, 120),
  };
}

async function list(req, res, me) {
  const url = new URL(req.url, 'http://localhost');
  const q = String(url.searchParams.get('q') || '').trim().toLowerCase().slice(0, 60);
  let uid = me.id;
  const want = Number(url.searchParams.get('agent'));
  if (me.is_admin && Number.isInteger(want) && want > 0) uid = want;
  const like = `%${q}%`;
  const digits = q.replace(/\D/g, '');
  const dlike = digits.length >= 3 ? `%${digits}%` : '%__none__%';

  // The desktop page refreshes this list every half minute, which is also how
  // the phone knows to check for calls quickly while the page is open.
  await sql`update users set desktop_seen_at = now() where id = ${me.id}`;
  const rows = await sql`
    select id, phone, name, city, pending_amount, notes,
           to_char(follow_up, 'YYYY-MM-DD') as follow_up,
           last_disposition, last_call_at, calls_count, updated_at
      from leads
     where user_id = ${uid}
       and (${q} = '' or lower(coalesce(name, '')) like ${like}
            or lower(coalesce(city, '')) like ${like} or phone like ${dlike})
     order by (follow_up is not null and follow_up <= current_date) desc,
              (last_call_at is null) desc,
              follow_up nulls last, last_call_at nulls first, id
     limit 1000`;
  const phone = await sql`
    select max(last_seen_at) as seen from device_tokens
     where user_id = ${me.id} and revoked = false
       and coalesce(device_label, '') not like 'Desktop%'`;
  const seen = phone[0] && phone[0].seen ? new Date(phone[0].seen) : null;
  const out = {
    leads: rows.map((r) => ({
      ...r,
      pending_amount: r.pending_amount == null ? null : Number(r.pending_amount),
    })),
    me: { id: me.id, name: me.name || '', is_admin: !!me.is_admin },
    phone_seen_at: seen ? seen.toISOString() : null,
    phone_online: !!seen && Date.now() - seen.getTime() < 3 * 60 * 1000,
  };
  if (me.is_admin) {
    out.agents = await sql`
      select u.id, coalesce(nullif(u.name, ''), u.email) as name, u.agent_id,
             (select count(*)::int from leads l where l.user_id = u.id) as leads
        from users u where u.is_active = true order by 2`;
  }
  return json(res, 200, out);
}

async function save(res, me, b) {
  const l = cleanLead(b);
  if (!l) return json(res, 400, { error: 'bad_phone', message: 'Enter a 10 digit mobile number.' });
  const id = Number(b.id);
  if (Number.isInteger(id) && id > 0) {
    const rows = await sql`
      update leads set phone = ${l.phone}, name = ${l.name}, city = ${l.city},
             pending_amount = ${l.pending_amount}, notes = ${l.notes},
             follow_up = ${l.follow_up}, updated_at = now()
       where id = ${id} and (user_id = ${me.id} or ${!!me.is_admin})
       returning id`;
    if (!rows.length) return json(res, 404, { error: 'not_found' });
    return json(res, 200, { ok: true, id: rows[0].id });
  }
  const rows = await sql`
    insert into leads (user_id, phone, name, city, pending_amount, notes, follow_up, created_by)
    values (${me.id}, ${l.phone}, ${l.name}, ${l.city}, ${l.pending_amount}, ${l.notes},
            ${l.follow_up}, ${me.id})
    on conflict (user_id, phone) do update set
      name = coalesce(excluded.name, leads.name), city = coalesce(excluded.city, leads.city),
      pending_amount = coalesce(excluded.pending_amount, leads.pending_amount),
      notes = coalesce(excluded.notes, leads.notes),
      follow_up = coalesce(excluded.follow_up, leads.follow_up), updated_at = now()
    returning id`;
  return json(res, 200, { ok: true, id: rows[0].id });
}

async function importRows(res, me, b) {
  const raw = Array.isArray(b.rows) ? b.rows : [];
  if (!raw.length) return json(res, 400, { error: 'no_rows' });
  if (raw.length > MAX_IMPORT) {
    return json(res, 400, { error: 'too_many', message: `Up to ${MAX_IMPORT} rows at a time.` });
  }
  let owners = null;
  if (me.is_admin) {
    const users = await sql`select id, email, agent_id, phone_number from users where is_active = true`;
    owners = new Map();
    for (const u of users) {
      const p = phoneDigits(u.phone_number);
      if (p) owners.set(p, u.id);
      if (u.agent_id) owners.set(String(u.agent_id).trim().toLowerCase(), u.id);
      if (u.email) owners.set(String(u.email).trim().toLowerCase(), u.id);
    }
  }
  const seen = new Set();
  const cols = {
    uid: [], phone: [], name: [], city: [], amt: [], notes: [], fu: [],
  };
  const skipped = [];
  raw.forEach((r, i) => {
    const l = cleanLead(r);
    if (!l) {
      skipped.push({ row: i + 1, why: 'no 10 digit mobile number' });
      return;
    }
    let uid = me.id;
    if (owners && l.agent) {
      const k = phoneDigits(l.agent) || l.agent.toLowerCase();
      if (!owners.has(k)) {
        skipped.push({ row: i + 1, why: `agent not found: ${l.agent}` });
        return;
      }
      uid = owners.get(k);
    }
    const key = `${uid}:${l.phone}`;
    if (seen.has(key)) {
      skipped.push({ row: i + 1, why: 'repeated in the file' });
      return;
    }
    seen.add(key);
    cols.uid.push(uid);
    cols.phone.push(l.phone);
    cols.name.push(l.name);
    cols.city.push(l.city);
    cols.amt.push(l.pending_amount);
    cols.notes.push(l.notes);
    cols.fu.push(l.follow_up);
  });
  let saved = 0;
  if (cols.uid.length) {
    const rows = await sql`
      insert into leads (user_id, phone, name, city, pending_amount, notes, follow_up, created_by)
      select u, p, n, c, a, t, f, ${me.id}
        from unnest(${cols.uid}::int[], ${cols.phone}::text[], ${cols.name}::text[],
                    ${cols.city}::text[], ${cols.amt}::numeric[], ${cols.notes}::text[],
                    ${cols.fu}::date[]) as x(u, p, n, c, a, t, f)
      on conflict (user_id, phone) do update set
        name = coalesce(excluded.name, leads.name), city = coalesce(excluded.city, leads.city),
        pending_amount = coalesce(excluded.pending_amount, leads.pending_amount),
        notes = coalesce(excluded.notes, leads.notes),
        follow_up = coalesce(excluded.follow_up, leads.follow_up), updated_at = now()
      returning id`;
    saved = rows.length;
  }
  return json(res, 200, { ok: true, saved, skipped: skipped.slice(0, 50), skipped_count: skipped.length });
}

export default async function handler(req, res) {
  if (req.method !== 'GET' && req.method !== 'POST') return methodNotAllowed(res, ['GET', 'POST']);
  const me = await authenticate(req);
  if (!me) return json(res, 401, { error: 'unauthorised', message: 'Sign in again.' });
  try {
    await ensureSchema();
    if (req.method === 'GET') return await list(req, res, me);
    let b;
    try {
      b = (await readJson(req)) || {};
    } catch {
      return json(res, 400, { error: 'bad_json' });
    }
    if (b.action === 'import') return await importRows(res, me, b);
    if (b.action === 'delete') {
      const id = Number(b.id);
      const rows = await sql`
        delete from leads where id = ${Number.isInteger(id) ? id : 0}
           and (user_id = ${me.id} or ${!!me.is_admin}) returning id`;
      return json(res, rows.length ? 200 : 404, rows.length ? { ok: true } : { error: 'not_found' });
    }
    return await save(res, me, b);
  } catch (e) {
    console.error('leads failed', e);
    return json(res, 500, { error: 'server_error' });
  }
}
