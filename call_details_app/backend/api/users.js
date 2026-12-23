import {
  sql, json, readJson, authenticate, methodNotAllowed, hashPassword, ensureSchema,
  phoneDigits,
} from './_lib.js';

/**
 * Admin-only user management, so people can be added and removed with just an
 * API token - no database connection string on the laptop.
 *
 *   GET    /api/users                       list everyone
 *   POST   /api/users  {email, name, agent_id, phone_number, password, pin, is_admin}
 *                                           add, update, reset a password, or set
 *                                           the 4 digit PIN used to sign in by mobile
 *   DELETE /api/users?email=...             deactivate (keeps their call data)
 *   DELETE /api/users?email=...&purge=true  delete the user AND all their calls
 */

async function list(res) {
  const rows = await sql`
    select email, name, agent_id, phone_number, is_admin, is_active,
           password_hash is not null as has_password,
           pin_hash is not null as has_pin,
           coalesce(locked_until > now(), false) as locked,
           (select max(call_at) from calls c where c.user_id = users.id) as last_call,
           created_at,
           (select count(*)::int from calls c where c.user_id = users.id) as calls,
           (select count(*)::int from device_tokens t
             where t.user_id = users.id and t.revoked = false) as devices,
           (select count(*)::int from calls c
             where c.user_id = users.id and c.tracked and c.call_duration > 0
               and c.call_at > now() - interval '7 days') as tracked_7d,
           (select count(*)::int from recordings r join calls c using (call_key)
             where r.user_id = users.id and r.status = 'uploaded'
               and c.call_at > now() - interval '7 days') as recordings_7d
      from users
     order by email`;
  return json(res, 200, { count: rows.length, users: rows });
}

async function upsert(req, res) {
  const body = await readJson(req);
  if (!body) return json(res, 400, { error: 'bad_json' });

  // Agents without a work email are keyed by their mobile number instead.
  let email = String(body.email || '').trim().toLowerCase();
  if (!email && phoneDigits(body.phone_number)) {
    email = `${phoneDigits(body.phone_number)}@phone.local`;
  }
  if (!email || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
    return json(res, 400, { error: 'bad_email', message: 'Enter a valid email address.' });
  }
  const password = body.password ? String(body.password) : null;
  if (password !== null && password.length < 8) {
    return json(res, 400, {
      error: 'weak_password',
      message: 'Use at least 8 characters.',
    });
  }

  const pin = body.pin !== undefined && body.pin !== null && body.pin !== ''
    ? String(body.pin) : null;
  if (pin !== null && !/^\d{4}$/.test(pin)) {
    return json(res, 400, { error: 'bad_pin', message: 'The PIN must be exactly 4 digits.' });
  }

  const hash = password ? hashPassword(password) : null;
  const pinHash = pin ? hashPassword(pin) : null;
  const name = String(body.name || '').trim();
  const agentId = String(body.agent_id || '').trim();
  const phone = String(body.phone_number || '').trim();
  const isAdmin = !!body.is_admin;

  // Fields left out keep whatever the row already had, so posting just an email
  // and a password is a password reset and nothing else.
  await sql`
    insert into users (email, name, agent_id, phone_number, is_admin, password_hash, pin_hash)
    values (${email}, ${name}, ${agentId}, ${phone}, ${isAdmin}, ${hash}, ${pinHash})
    on conflict (email) do update
      set name          = coalesce(nullif(excluded.name, ''), users.name),
          agent_id      = coalesce(nullif(excluded.agent_id, ''), users.agent_id),
          phone_number  = coalesce(nullif(excluded.phone_number, ''), users.phone_number),
          is_admin      = excluded.is_admin or users.is_admin,
          password_hash = coalesce(excluded.password_hash, users.password_hash),
          pin_hash      = coalesce(excluded.pin_hash, users.pin_hash),
          failed_logins = case when excluded.pin_hash is null then users.failed_logins else 0 end,
          locked_until  = case when excluded.pin_hash is null then users.locked_until else null end,
          is_active     = true`;

  const rows = await sql`
    select email, name, agent_id, phone_number, is_admin, is_active,
           password_hash is not null as has_password,
           pin_hash is not null as has_pin
      from users where lower(email) = ${email}`;
  return json(res, 200, {
    user: rows[0],
    warning: rows[0] && rows[0].has_pin ? undefined
      : 'No PIN set yet, so this person cannot sign in to app v4 by mobile number.',
  });
}

async function remove(req, res, me) {
  const url = new URL(req.url, 'http://localhost');
  const email = String(url.searchParams.get('email') || '').trim().toLowerCase();
  const purge = url.searchParams.get('purge') === 'true';

  if (!email) return json(res, 400, { error: 'no_email' });
  // Removing yourself would lock the last admin out of their own backend.
  if (email === String(me.email).toLowerCase()) {
    return json(res, 400, {
      error: 'cannot_remove_self',
      message: 'You cannot remove the account you are signed in with.',
    });
  }

  const found = await sql`select id from users where lower(email) = ${email}`;
  if (!found.length) return json(res, 404, { error: 'not_found', email });

  if (purge) {
    // The foreign keys cascade, so this takes their calls and tokens with it.
    const counted = await sql`
      select count(*)::int as n from calls where user_id = ${found[0].id}`;
    await sql`delete from users where id = ${found[0].id}`;
    return json(res, 200, {
      removed: email, purged: true, calls_deleted: counted[0].n,
    });
  }

  // Default: deactivate and revoke devices, keeping the call history intact.
  await sql`update users set is_active = false where id = ${found[0].id}`;
  await sql`update device_tokens set revoked = true where user_id = ${found[0].id}`;
  return json(res, 200, {
    removed: email, purged: false,
    note: 'Deactivated and signed out everywhere. Their calls are still stored.',
  });
}

export default async function handler(req, res) {
  const me = await authenticate(req);
  if (!me) {
    return json(res, 401, { error: 'unauthorised', message: 'Sign in again.' });
  }
  if (!me.is_admin) {
    return json(res, 403, { error: 'admin_only', message: 'Admin access required.' });
  }
  try {
    await ensureSchema();
    if (req.method === 'GET') return await list(res);
    if (req.method === 'POST') return await upsert(req, res);
    if (req.method === 'DELETE') return await remove(req, res, me);
    return methodNotAllowed(res, ['GET', 'POST', 'DELETE']);
  } catch (e) {
    console.error('users failed', e);
    return json(res, 500, { error: 'server_error' });
  }
}
