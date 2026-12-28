import {
  sql, json, readJson, authenticate, methodNotAllowed, ensureSchema, phoneDigits,
} from './_lib.js';

/**
 * What happened on a call placed from the app (app v5.3).
 *
 *   POST /api/dispositions {call_key, disposition, promise_date?, amount?, right_number?}
 *
 * Saved by call_key, so it can arrive before or after the call row itself;
 * GET /api/calls joins it on. Sending it again replaces it.
 */
export const DISPOSITIONS = {
  will_pay: 'He will pay',
  own_now: 'Interested in Own Now',
  dto: 'Interested in DTO',
  partial: 'Partial Payment',
  wrong_number: 'Wrong number',
  not_connected: 'Not connected',
  other: 'Other',
};

export function checkDisposition(b) {
  const code = String(b.disposition || '');
  if (!DISPOSITIONS[code]) return { error: 'bad_disposition' };
  const out = { code, label: DISPOSITIONS[code], date: null, amount: null, right: null };
  if (code === 'will_pay') {
    const d = String(b.promise_date || '');
    if (!/^\d{4}-\d{2}-\d{2}$/.test(d) || Number.isNaN(Date.parse(d + 'T00:00:00Z'))) {
      return { error: 'promise_date_needed' };
    }
    out.date = d;
  }
  if (code === 'partial') {
    const a = Number(b.amount);
    if (!Number.isFinite(a) || a <= 0 || a > 10000000) return { error: 'amount_needed' };
    out.amount = Math.round(a * 100) / 100;
  }
  if (code === 'wrong_number' && b.right_number) {
    out.right = phoneDigits(b.right_number) || null;
  }
  return out;
}

export default async function handler(req, res) {
  if (req.method !== 'POST') return methodNotAllowed(res, ['POST']);
  const user = await authenticate(req);
  if (!user) return json(res, 401, { error: 'unauthorised', message: 'Sign in again.' });
  let body;
  try {
    body = await readJson(req);
  } catch {
    return json(res, 400, { error: 'bad_json' });
  }
  const key = String((body && body.call_key) || '').slice(0, 80);
  if (!key) return json(res, 400, { error: 'no_call_key' });
  const d = checkDisposition(body || {});
  if (d.error) return json(res, 400, { error: d.error });
  try {
    await ensureSchema();
    // A call already on the server must be this person's own.
    const owner = await sql`select user_id from calls where call_key = ${key}`;
    if (owner.length && owner[0].user_id !== user.id) return json(res, 403, { error: 'not_your_call' });
    const prev = await sql`select user_id from dispositions where call_key = ${key}`;
    if (prev.length && prev[0].user_id !== user.id) return json(res, 403, { error: 'not_your_call' });
    await sql`
      insert into dispositions (call_key, user_id, disposition, promise_date, amount, right_number)
      values (${key}, ${user.id}, ${d.label}, ${d.date}, ${d.amount}, ${d.right})
      on conflict (call_key) do update set
        disposition = excluded.disposition, promise_date = excluded.promise_date,
        amount = excluded.amount, right_number = excluded.right_number, updated_at = now()`;
    return json(res, 200, { ok: true });
  } catch (e) {
    console.error('disposition failed', e);
    return json(res, 500, { error: 'server_error' });
  }
}
