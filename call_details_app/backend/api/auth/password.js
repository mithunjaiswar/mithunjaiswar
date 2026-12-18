import {
  sql, json, readJson, authenticate, methodNotAllowed,
  hashPassword, verifyPassword,
} from '../_lib.js';

/**
 * POST /api/auth/password  { "current_password": "...", "new_password": "..." }
 *
 * Lets someone change their own password from the app. The current one has to be
 * supplied, so a phone left unlocked cannot be used to take the account over.
 *
 * Every other device belonging to that person is signed out, which is the point
 * of changing a password you think somebody else knows. The device making the
 * request keeps working.
 */
export default async function handler(req, res) {
  if (req.method !== 'POST') return methodNotAllowed(res, ['POST']);

  const me = await authenticate(req);
  if (!me) {
    return json(res, 401, { error: 'unauthorised', message: 'Sign in again.' });
  }

  const body = await readJson(req);
  if (!body) return json(res, 400, { error: 'bad_json' });

  const current = String(body.current_password || '');
  const next = String(body.new_password || '');

  if (!current) {
    return json(res, 400, {
      error: 'no_current', message: 'Enter your current password.',
    });
  }
  if (next.length < 8) {
    return json(res, 400, {
      error: 'weak_password', message: 'Use at least 8 characters.',
    });
  }
  if (next === current) {
    return json(res, 400, {
      error: 'same_password', message: 'That is your current password.',
    });
  }

  try {
    const rows = await sql`select password_hash from users where id = ${me.id}`;
    if (!rows.length || !verifyPassword(current, rows[0].password_hash)) {
      return json(res, 403, {
        error: 'wrong_password', message: 'Your current password is not right.',
      });
    }

    await sql`
      update users set password_hash = ${hashPassword(next)} where id = ${me.id}`;
    await sql`
      update device_tokens set revoked = true
       where user_id = ${me.id} and id <> ${me.token_id}`;

    return json(res, 200, { ok: true, message: 'Password changed.' });
  } catch (e) {
    console.error('password change failed', e);
    return json(res, 500, { error: 'server_error' });
  }
}
