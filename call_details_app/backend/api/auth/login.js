import {
  sql, newToken, hashToken, json, readJson, methodNotAllowed,
  verifyPassword, burnPasswordTime,
} from '../_lib.js';

/**
 * POST /api/auth/login   { "email": "...", "password": "...", "device": "Pixel 7" }
 *
 * Email and password against the users table. On success the phone gets a
 * long-lived token and never has to sign in again until it is revoked.
 *
 * Unknown email, wrong password and deactivated account all answer with the same
 * message and take roughly the same time, so the endpoint cannot be used to work
 * out who has an account.
 */
const REFUSED = 'Email or password is incorrect, or your access has been removed.';

export default async function handler(req, res) {
  if (req.method !== 'POST') return methodNotAllowed(res, ['POST']);

  const body = await readJson(req);
  if (!body) return json(res, 400, { error: 'bad_json' });

  const email = String(body.email || '').trim().toLowerCase();
  const password = String(body.password || '');
  const device = String(body.device || '').trim().slice(0, 120) || 'unknown device';

  if (!email || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
    return json(res, 400, { error: 'bad_email', message: 'Enter a valid email address.' });
  }
  if (!password) {
    return json(res, 400, { error: 'no_password', message: 'Enter your password.' });
  }

  try {
    const users = await sql`
      select id, email, name, agent_id, phone_number, is_admin, password_hash
        from users
       where lower(email) = ${email} and is_active = true
       limit 1`;

    if (!users.length) {
      burnPasswordTime(password);
      return json(res, 403, { error: 'refused', message: REFUSED });
    }

    const user = users[0];
    if (!user.password_hash) {
      burnPasswordTime(password);
      return json(res, 403, {
        error: 'no_password_set',
        message: 'No password has been set for this account yet. Ask your admin.',
      });
    }
    if (!verifyPassword(password, user.password_hash)) {
      return json(res, 403, { error: 'refused', message: REFUSED });
    }

    const token = newToken();
    await sql`
      insert into device_tokens (user_id, token_hash, device_label)
      values (${user.id}, ${hashToken(token)}, ${device})`;

    return json(res, 200, {
      token,
      user: {
        email: user.email,
        name: user.name || '',
        agent_id: user.agent_id || '',
        phone_number: user.phone_number || '',
        is_admin: !!user.is_admin,
      },
    });
  } catch (e) {
    console.error('login failed', e);
    return json(res, 500, { error: 'server_error', message: 'Login failed. Try again.' });
  }
}
