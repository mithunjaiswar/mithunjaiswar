import { json, readJson, authenticate, ensureSchema, methodNotAllowed } from './_lib.js';
import { sheetInfo, createSheet, syncSheet, pendingCount } from './_sheets.js';

/**
 * The central Google Sheet, admin only.
 *
 *   POST /api/sheet {action:"status"}  -> link, last sync, rows still to copy
 *   POST /api/sheet {action:"create"}  -> makes the sheet and queues every call for it
 *   POST /api/sheet {action:"sync"}    -> copies waiting calls now (about 20 seconds' worth)
 */
export default async function handler(req, res) {
  if (req.method !== 'POST') return methodNotAllowed(res, ['POST']);
  const me = await authenticate(req);
  if (!me) return json(res, 401, { error: 'unauthorised', message: 'Sign in again.' });
  if (!me.is_admin) return json(res, 403, { error: 'admin_only', message: 'Admin access required.' });
  try {
    await ensureSchema();
    const body = (await readJson(req)) || {};
    if (body.action === 'create') {
      const info = await createSheet(String(body.title || '').slice(0, 100));
      const first = await syncSheet({ budgetMs: 15000, force: true });
      return json(res, 200, { sheet: info, sync: first, pending: await pendingCount() });
    }
    if (body.action === 'sync') {
      const out = await syncSheet({ budgetMs: 20000, force: true });
      return json(res, 200, { sheet: await sheetInfo(), sync: out, pending: await pendingCount() });
    }
    return json(res, 200, { sheet: await sheetInfo(), pending: await pendingCount() });
  } catch (e) {
    console.error('sheet failed', e);
    return json(res, e.status && e.status < 500 ? 400 : 500, { error: 'sheet_error', message: e.message || 'Sheet error' });
  }
}
