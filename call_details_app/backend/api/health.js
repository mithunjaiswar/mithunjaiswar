import { sql, json } from './_lib.js';
import { driveConfigured } from './_drive.js';

/** GET /api/health - is the function up and can it reach the database. */
export default async function handler(req, res) {
  try {
    const rows = await sql`select count(*)::int as users from users`;
    return json(res, 200, { ok: true, users: rows[0].users, recordings_storage: await driveConfigured().catch(() => false) });
  } catch (e) {
    console.error('health failed', e);
    return json(res, 500, { ok: false, error: 'database_unreachable' });
  }
}
