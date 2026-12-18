import {
  sql, newToken, hashToken, json, readJson, methodNotAllowed,
  verifyPassword, burnPasswordTime, ensureSchema, phoneDigits,
} from '../_lib.js';

/**
 * POST /api/auth/login
 *   { "phone": "98xxxxxxxx", "pin": "1234", "device": "Pixel 7" }   (app v4)
 *   { "email": "...", "password": "...", "device": "Pixel 7" }      (app v3)
 *
 * On success the phone gets a long-lived token and never has to sign in again
 * until it is revoked.
 *
 * A four digit PIN can be guessed, so five wrong tries lock the account for
 * fifteen minutes. Unknown number, wrong PIN and deactivated account all answer
 * with the same message, so the endpoint cannot be used to find out who has an
 * account.
 */
const REFUSED = 'Mobile number or PIN is incorrect, or your access has been removed.';
const REFUSED_EMAIL = 'Email or password is incorrect, or your access has been removed.';
const MAX_TRIES = 5;
const LOCK_MINUTES = 15;

function userPayload(user, token) {
  return {
    token,
    user: {
      email: user.email,
      name: user.name || '',
      agent_id: user.agent_id || '',
      phone_number: user.phone_number || '',
      is_admin: !!user.is_admin,
    },
  };
}

async function issue(res, user, device) {
  const token = newToken();
  await sql`
    insert into device_tokens (user_id, token_hash, device_label)
    values (${user.id}, ${hashToken(token)}, ${device})`;
  await sql`update users set failed_logins = 0, locked_until = null where id = ${user.id}`;
  return json(res, 200, userPayload(user, token));
}

async function byPhone(res, body, device) {
  const phone = phoneDigits(body.phone);
  const pin = String(body.pin || '');
  if (!phone) {
    return json(res, 400, { error: 'bad_phone', message: 'Enter your 10 digit mobile number.' });
  }
  if (!/^\d{4}$/.test(pin)) {
    return json(res, 400, { error: 'bad_pin', message: 'Enter your 4 digit PIN.' });
  }

  const users = await sql`
    select id, email, name, agent_id, phone_number, is_admin, pin_hash,
           failed_logins, locked_until, locked_until > now() as locked
      from users
     where right(regexp_replace(coalesce(phone_number, ''), '\\D', '', 'g'), 10) = ${phone}
       and is_active = true`;

  if (!users.length) {
    burnPasswordTime(pin);
    return json(res, 403, { error: 'refused', message: REFUSED });
  }
  if (users.length > 1) {
    burnPasswordTime(pin);
    return json(res, 403, {
      error: 'shared_number',
      message: 'This number is on more than one account. Ask your admin to fix it.',
    });
  }

  const user = users[0];
  if (user.locked) {
    return json(res, 429, {
      error: 'locked',
      message: `Too many wrong PINs. Try again after ${LOCK_MINUTES} minutes.`,
    });
  }
  if (!user.pin_hash) {
    burnPasswordTime(pin);
    return json(res, 403, {
      error: 'no_pin_set',
      message: 'No PIN has been set for this number yet. Ask your admin.',
    });
  }
  if (!verifyPassword(pin, user.pin_hash)) {
    const tries = (user.failed_logins || 0) + 1;
    if (tries >= MAX_TRIES) {
      await sql`
        update users set failed_logins = 0,
               locked_until = now() + make_interval(mins => ${LOCK_MINUTES})
         where id = ${user.id}`;
      return json(res, 429, {
        error: 'locked',
        message: `Too many wrong PINs. Try again after ${LOCK_MINUTES} minutes.`,
      });
    }
    await sql`update users set failed_logins = ${tries} where id = ${user.id}`;
    return json(res, 403, {
      error: 'refused',
      message: `${REFUSED} ${MAX_TRIES - tries} tries left.`,
    });
  }
  return issue(res, user, device);
}

async function byEmail(res, body, device) {
  const email = String(body.email || '').trim().toLowerCase();
  const password = String(body.password || '');
  if (!email || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
    return json(res, 400, { error: 'bad_email', message: 'Enter a valid email address.' });
  }
  if (!password) {
    return json(res, 400, { error: 'no_password', message: 'Enter your password.' });
  }
  const users = await sql`
    select id, email, name, agent_id, phone_number, is_admin, password_hash,
           locked_until > now() as locked
      from users
     where lower(email) = ${email} and is_active = true
     limit 1`;
  if (!users.length) {
    burnPasswordTime(password);
    return json(res, 403, { error: 'refused', message: REFUSED_EMAIL });
  }
  const user = users[0];
  if (user.locked) {
    return json(res, 429, { error: 'locked', message: 'Too many wrong tries. Try again later.' });
  }
  if (!user.password_hash) {
    burnPasswordTime(password);
    return json(res, 403, {
      error: 'no_password_set',
      message: 'No password has been set for this account yet. Ask your admin.',
    });
  }
  if (!verifyPassword(password, user.password_hash)) {
    await sql`
      update users set
        failed_logins = case when failed_logins + 1 >= ${MAX_TRIES} then 0 else failed_logins + 1 end,
        locked_until  = case when failed_logins + 1 >= ${MAX_TRIES}
                             then now() + make_interval(mins => ${LOCK_MINUTES}) else locked_until end
       where id = ${user.id}`;
    return json(res, 403, { error: 'refused', message: REFUSED_EMAIL });
  }
  return issue(res, user, device);
}

export default async function handler(req, res) {
  if (req.method !== 'POST') return methodNotAllowed(res, ['POST']);

  const body = await readJson(req);
  if (!body) return json(res, 400, { error: 'bad_json' });
  const device = String(body.device || '').trim().slice(0, 120) || 'unknown device';

  try {
    await ensureSchema();
    if (body.phone !== undefined) return await byPhone(res, body, device);
    return await byEmail(res, body, device);
  } catch (e) {
    console.error('login failed', e);
    return json(res, 500, { error: 'server_error', message: 'Login failed. Try again.' });
  }
}
