import crypto from 'node:crypto';
import { sql } from './_lib.js';

/**
 * Google Drive for call recordings. Two ways to connect:
 *
 * 1. A person's own Google account (OAuth). Env GDRIVE_CLIENT_ID and
 *    GDRIVE_CLIENT_SECRET; an admin then presses "Connect Google Drive" on
 *    /admin. The refresh token is kept encrypted in app_settings and the backend
 *    makes its own "Call Recordings" folder in that person's My Drive. Scope is
 *    drive.file, so it only ever sees files it created itself.
 * 2. A service account on a Shared Drive. Env GDRIVE_SA_JSON and GDRIVE_FOLDER_ID.
 *    Used when set, ahead of option 1.
 *
 * Either way the phone never sees a credential: the backend opens a resumable
 * upload and hands the phone only the session URL, so audio goes straight to
 * Drive and never through Vercel's 4.5 MB request limit.
 */
export const OAUTH_SCOPE = 'https://www.googleapis.com/auth/drive.file openid email';
let cached = { token: null, exp: 0 };
let link = null; // { refresh, folder, email } from app_settings

function b64url(v) {
  return Buffer.from(v).toString('base64').replace(/=+$/, '').replace(/\+/g, '-').replace(/\//g, '_');
}

function useServiceAccount() {
  return !!(process.env.GDRIVE_SA_JSON && process.env.GDRIVE_FOLDER_ID);
}

export function oauthReady() {
  return !!(process.env.GDRIVE_CLIENT_ID && process.env.GDRIVE_CLIENT_SECRET);
}

// ------------------------------------------------- encrypted settings

function key() {
  return crypto.createHash('sha256').update('call-details-drive:' + process.env.GDRIVE_CLIENT_SECRET).digest();
}

function seal(text) {
  const iv = crypto.randomBytes(12);
  const c = crypto.createCipheriv('aes-256-gcm', key(), iv);
  const out = Buffer.concat([c.update(text, 'utf8'), c.final()]);
  return [iv, c.getAuthTag(), out].map((b) => b.toString('base64')).join('.');
}

function open(sealed) {
  const [iv, tag, data] = sealed.split('.').map((x) => Buffer.from(x, 'base64'));
  const d = crypto.createDecipheriv('aes-256-gcm', key(), iv);
  d.setAuthTag(tag);
  return Buffer.concat([d.update(data), d.final()]).toString('utf8');
}

async function loadLink() {
  if (link) return link;
  if (!oauthReady()) return null;
  const rows = await sql`select value from app_settings where key = 'drive_link'`;
  if (!rows.length) return null;
  try {
    link = JSON.parse(open(rows[0].value));
  } catch {
    return null; // client secret changed: connect again
  }
  return link;
}

export async function saveLink(value) {
  await sql`
    insert into app_settings (key, value) values ('drive_link', ${seal(JSON.stringify(value))})
    on conflict (key) do update set value = excluded.value, updated_at = now()`;
  link = value;
  cached = { token: null, exp: 0 };
}

/** What the admin page shows. */
export async function driveStatus() {
  if (useServiceAccount()) return { connected: true, mode: 'service_account', folder: process.env.GDRIVE_FOLDER_ID };
  const l = await loadLink();
  return {
    connected: !!l,
    mode: l ? 'google_account' : null,
    account: l ? l.email : null,
    folder: l ? l.folder : null,
    can_connect: oauthReady(),
  };
}

export async function driveConfigured() {
  return useServiceAccount() || !!(await loadLink());
}

export async function folderId() {
  if (useServiceAccount()) return process.env.GDRIVE_FOLDER_ID;
  const l = await loadLink();
  return l ? l.folder : null;
}

// ------------------------------------------------------ access tokens

async function tokenRequest(params) {
  const r = await fetch('https://oauth2.googleapis.com/token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams(params),
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(`drive auth failed: ${r.status} ${j.error || ''}`);
  return j;
}

export async function accessToken() {
  const now = Math.floor(Date.now() / 1000);
  if (cached.token && cached.exp - 60 > now) return cached.token;
  let j;
  if (useServiceAccount()) {
    const sa = JSON.parse(process.env.GDRIVE_SA_JSON);
    const head = b64url(JSON.stringify({ alg: 'RS256', typ: 'JWT' }));
    const claim = b64url(JSON.stringify({
      iss: sa.client_email,
      scope: 'https://www.googleapis.com/auth/drive',
      aud: 'https://oauth2.googleapis.com/token',
      iat: now,
      exp: now + 3600,
    }));
    const signer = crypto.createSign('RSA-SHA256');
    signer.update(`${head}.${claim}`);
    j = await tokenRequest({
      grant_type: 'urn:ietf:params:oauth:grant-type:jwt-bearer',
      assertion: `${head}.${claim}.${b64url(signer.sign(sa.private_key))}`,
    });
  } else {
    const l = await loadLink();
    if (!l) throw new Error('drive not connected');
    j = await tokenRequest({
      grant_type: 'refresh_token',
      refresh_token: l.refresh,
      client_id: process.env.GDRIVE_CLIENT_ID,
      client_secret: process.env.GDRIVE_CLIENT_SECRET,
    });
  }
  cached = { token: j.access_token, exp: now + (j.expires_in || 3600) };
  return cached.token;
}

// ------------------------------------------------------------ OAuth flow

export function redirectUri(req) {
  const host = req.headers['x-forwarded-host'] || req.headers.host;
  return `https://${host}/api/drive-auth`;
}

/** A state value only this backend can produce, valid for 10 minutes. */
export function makeState(userId) {
  const body = b64url(JSON.stringify({ u: userId, e: Date.now() + 10 * 60 * 1000 }));
  const mac = b64url(crypto.createHmac('sha256', key()).update(body).digest());
  return `${body}.${mac}`;
}

export function checkState(state) {
  const [body, mac] = String(state || '').split('.');
  if (!body || !mac) return null;
  const want = b64url(crypto.createHmac('sha256', key()).update(body).digest());
  if (want.length !== mac.length || !crypto.timingSafeEqual(Buffer.from(want), Buffer.from(mac))) return null;
  const j = JSON.parse(Buffer.from(body.replace(/-/g, '+').replace(/_/g, '/'), 'base64').toString('utf8'));
  return j.e > Date.now() ? j : null;
}

export function consentUrl(req, userId) {
  const q = new URLSearchParams({
    client_id: process.env.GDRIVE_CLIENT_ID,
    redirect_uri: redirectUri(req),
    response_type: 'code',
    scope: OAUTH_SCOPE,
    access_type: 'offline',
    prompt: 'consent',
    state: makeState(userId),
  });
  return `https://accounts.google.com/o/oauth2/v2/auth?${q}`;
}

/** Finishes the consent: keeps the refresh token and makes the folder. */
export async function finishConsent(req, code) {
  const j = await tokenRequest({
    grant_type: 'authorization_code',
    code,
    redirect_uri: redirectUri(req),
    client_id: process.env.GDRIVE_CLIENT_ID,
    client_secret: process.env.GDRIVE_CLIENT_SECRET,
  });
  if (!j.refresh_token) throw new Error('Google did not return a refresh token. Remove the app at myaccount.google.com/permissions and connect again.');
  let email = '';
  try {
    email = JSON.parse(Buffer.from(String(j.id_token).split('.')[1].replace(/-/g, '+').replace(/_/g, '/'), 'base64').toString('utf8')).email || '';
  } catch { /* the email is only for display */ }

  // Keep the old folder when the same account connects again.
  const old = await loadLink().catch(() => null);
  let folder = old && old.email === email ? old.folder : null;
  if (!folder) {
    const r = await fetch('https://www.googleapis.com/drive/v3/files?fields=id', {
      method: 'POST',
      headers: { Authorization: `Bearer ${j.access_token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'Call Recordings', mimeType: 'application/vnd.google-apps.folder' }),
    });
    const f = await r.json().catch(() => ({}));
    if (!r.ok || !f.id) throw new Error(`could not create the folder: ${r.status}`);
    folder = f.id;
  }
  await saveLink({ refresh: j.refresh_token, folder, email });
  return { folder, email };
}

// ---------------------------------------------------------- uploading

/** Opens a resumable upload and returns its session URL. */
export async function startUpload(name, mime, size) {
  const token = await accessToken();
  const r = await fetch(
    'https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&supportsAllDrives=true&fields=id',
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json; charset=UTF-8',
        'X-Upload-Content-Type': mime,
        'X-Upload-Content-Length': String(size),
      },
      body: JSON.stringify({ name, parents: [await folderId()] }),
    },
  );
  const url = r.headers.get('location');
  if (!r.ok || !url) throw new Error(`drive session failed: ${r.status}`);
  return url;
}

/** True when the file exists on Drive inside the recordings folder. */
export async function fileInFolder(fileId) {
  const token = await accessToken();
  const r = await fetch(
    `https://www.googleapis.com/drive/v3/files/${encodeURIComponent(fileId)}?supportsAllDrives=true&fields=id,parents`,
    { headers: { Authorization: `Bearer ${token}` } },
  );
  if (!r.ok) return false;
  const j = await r.json();
  return Array.isArray(j.parents) && j.parents.includes(await folderId());
}
