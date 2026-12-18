import { json, readJson, authenticate, ensureSchema } from './_lib.js';
import { oauthReady, consentUrl, checkState, finishConsent, driveStatus } from './_drive.js';

/**
 * Connects the Google Drive that call recordings go to.
 *
 *   POST /api/drive-auth {action:"status"}   (admin)  -> where recordings go
 *   POST /api/drive-auth {action:"start"}    (admin)  -> {url} of Google's consent page
 *   GET  /api/drive-auth?code=..&state=..             Google sends the admin back here
 */
function page(res, status, title, body) {
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  res.setHeader('Content-Type', 'text/html; charset=utf-8');
  res.status(status).send(`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(title)}</title><body style="font:15px system-ui,sans-serif;max-width:560px;margin:40px auto;padding:0 16px;color:#1d2327">
<h2 style="color:#00695C">${esc(title)}</h2><p>${body}</p><p><a href="/admin">Back to admin</a></p></body>`);
}

export default async function handler(req, res) {
  try {
    await ensureSchema();
    if (req.method === 'GET') {
      const url = new URL(req.url, 'http://localhost');
      if (url.searchParams.get('error')) {
        return page(res, 400, 'Not connected', 'Google sign-in was cancelled. Nothing changed.');
      }
      if (!oauthReady()) return page(res, 503, 'Not set up', 'Drive sign-in is not configured on the server yet.');
      if (!checkState(url.searchParams.get('state'))) {
        return page(res, 400, 'Link expired', 'Start again from the admin page.');
      }
      const out = await finishConsent(req, url.searchParams.get('code'));
      const link = `https://drive.google.com/drive/folders/${encodeURIComponent(out.folder)}`;
      return page(res, 200, 'Google Drive connected',
        `Call recordings will be saved in the <b>Call Recordings</b> folder of ${out.email ? `<b>${out.email.replace(/[<>&"]/g, '')}</b>` : 'this account'}: `
        + `<a href="${link}" target="_blank" rel="noopener">open folder</a>.`);
    }

    const me = await authenticate(req);
    if (!me) return json(res, 401, { error: 'unauthorised', message: 'Sign in again.' });
    if (!me.is_admin) return json(res, 403, { error: 'admin_only', message: 'Admin access required.' });
    const body = (await readJson(req)) || {};
    if (body.action === 'start') {
      if (!oauthReady()) {
        return json(res, 503, { error: 'not_setup', message: 'GDRIVE_CLIENT_ID and GDRIVE_CLIENT_SECRET are not set on the server yet.' });
      }
      return json(res, 200, { url: consentUrl(req, me.id) });
    }
    return json(res, 200, await driveStatus());
  } catch (e) {
    console.error('drive-auth failed', e);
    if (req.method === 'GET') return page(res, 500, 'Could not connect', String(e.message || e).replace(/[<>&"]/g, ''));
    return json(res, 500, { error: 'server_error' });
  }
}
