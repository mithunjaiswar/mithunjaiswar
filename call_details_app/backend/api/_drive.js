import crypto from 'node:crypto';

/**
 * Google Drive through a service account, for call recordings.
 *
 * Env:
 *   GDRIVE_SA_JSON    the service account key file (JSON), as one secret value
 *   GDRIVE_FOLDER_ID  a folder on a Shared Drive the service account is a member
 *                     of (Content manager). Service accounts have no storage of
 *                     their own, so a My Drive folder will not work.
 *
 * The phone never sees these. The backend opens a resumable upload session and
 * hands the phone only the session URL, so the audio goes straight to Drive and
 * never passes through Vercel's 4.5 MB request limit.
 */
let cached = { token: null, exp: 0 };

export function driveConfigured() {
  return !!(process.env.GDRIVE_SA_JSON && process.env.GDRIVE_FOLDER_ID);
}

function b64url(v) {
  return Buffer.from(v).toString('base64').replace(/=+$/, '').replace(/\+/g, '-').replace(/\//g, '_');
}

async function accessToken() {
  const now = Math.floor(Date.now() / 1000);
  if (cached.token && cached.exp - 60 > now) return cached.token;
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
  const jwt = `${head}.${claim}.${b64url(signer.sign(sa.private_key))}`;
  const r = await fetch('https://oauth2.googleapis.com/token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      grant_type: 'urn:ietf:params:oauth:grant-type:jwt-bearer',
      assertion: jwt,
    }),
  });
  if (!r.ok) throw new Error(`drive auth failed: ${r.status}`);
  const j = await r.json();
  cached = { token: j.access_token, exp: now + (j.expires_in || 3600) };
  return cached.token;
}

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
      body: JSON.stringify({ name, parents: [process.env.GDRIVE_FOLDER_ID] }),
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
    `https://www.googleapis.com/drive/v3/files/${encodeURIComponent(fileId)}?supportsAllDrives=true&fields=id,parents,size`,
    { headers: { Authorization: `Bearer ${token}` } },
  );
  if (!r.ok) return false;
  const j = await r.json();
  return Array.isArray(j.parents) && j.parents.includes(process.env.GDRIVE_FOLDER_ID);
}
