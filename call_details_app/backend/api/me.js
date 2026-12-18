import { sql, json, authenticate, ensureSchema, methodNotAllowed } from './_lib.js';

/**
 * GET /api/me?today=YYYY-MM-DD  (device token)
 *
 * What the app's profile card shows: who is signed in, and what the server has
 * actually received from them. "today" is the phone's own date, because the
 * server cannot know the agent's day boundary.
 */
export default async function handler(req, res) {
  if (req.method !== 'GET') return methodNotAllowed(res, ['GET']);
  const me = await authenticate(req);
  if (!me) return json(res, 401, { error: 'unauthorised', message: 'Sign in again.' });
  try {
    await ensureSchema();
    const url = new URL(req.url, 'http://localhost');
    const raw = url.searchParams.get('today') || '';
    const today = /^\d{4}-\d{2}-\d{2}$/.test(raw) ? raw : new Date().toISOString().slice(0, 10);

    const users = await sql`select email, name, agent_id, phone_number from users where id = ${me.id}`;
    const stats = await sql`
      select max(uploaded_at) as last_upload_at,
             max(call_at)     as last_call_at,
             count(*) filter (where call_date = ${today}::date)::int as today_calls,
             count(*) filter (where call_date = ${today}::date and call_type = 'connected')::int as today_connected,
             count(*) filter (where call_date > ${today}::date - 7)::int as week_calls,
             count(*) filter (where call_date > ${today}::date - 7 and call_type = 'connected')::int as week_connected
        from calls where user_id = ${me.id}`;
    const u = users[0] || {};
    const s = stats[0] || {};
    return json(res, 200, {
      user: {
        email: u.email || '', name: u.name || '', agent_id: u.agent_id || '', phone_number: u.phone_number || '',
      },
      uploads: {
        last_upload_at: s.last_upload_at ? new Date(s.last_upload_at).toISOString() : null,
        last_call_at: s.last_call_at ? new Date(s.last_call_at).toISOString() : null,
        today, today_calls: s.today_calls || 0, today_connected: s.today_connected || 0,
        week_calls: s.week_calls || 0, week_connected: s.week_connected || 0,
      },
    });
  } catch (e) {
    console.error('me failed', e);
    return json(res, 500, { error: 'server_error' });
  }
}
