# Call Details backend

A small Vercel project: email + password sign-in, call log ingest into Postgres,
and admin user management. No framework, one dependency.

| endpoint | who can call it | what it does |
| --- | --- | --- |
| `POST /api/auth/login` | anyone | `{phone, pin, device}` (app v4) or `{email, password, device}` (v3) → a device token. 5 wrong tries lock for 15 min |
| `POST /api/calls` | a device token | `{device, rows[]}` → upserts calls, ignoring repeats |
| `GET /api/calls` | a device token | query by `from`, `to`, `agent`; `format=csv` for a file |
| `POST /api/recordings` | a device token | `start` → a Google Drive upload URL for a call's recording; `done` → links the Drive file to the call |
| `GET /api/recordings` | a device token | recordings with Drive links, by `from` / `to` |
| `GET /api/health` | anyone | is the function up and can it see the database |
| `GET/POST/DELETE /api/users` | an **admin** token | list, add, update and remove people |

## Deploying

**1. Create the database.** In the Vercel dashboard: Storage → Create → Postgres
(it is Neon underneath). Or create a Neon project directly. Copy the connection
string.

**2. Create the tables.** Paste `schema.sql` into the SQL editor and run it.

**3. Create the first admin.** Nobody can sign in until you do. This hashes the
password, which a raw `insert` would not:

```bash
node setup.mjs --admin you@company.com --name "Your Name" --id your.id --password "..."
```

**4. Deploy.**

```bash
cd backend
npx vercel            # first run links the project
npx vercel --prod
```

**5. Set the environment variable.** In the Vercel project settings, add
`DATABASE_URL` with the connection string, for Production *and* Preview. Redeploy
after adding it.

**6. Check it.**

```bash
curl https://yourproject.vercel.app/api/health
# {"ok":true,"users":1}
```

**7. Point the app at it.** Open the app, enter `https://yourproject.vercel.app`
as the server address and your email, and sign in.

## Managing people

Easiest is `tools/manage_users.py`, which needs only an admin API token and works
from any machine:

```bash
python tools/manage_users.py list
python tools/manage_users.py add --email a@b.com --name "A B" --id a.b --password "..."
python tools/manage_users.py password --email a@b.com --password "new one"
python tools/manage_users.py remove --email a@b.com            # deactivate, keeps calls
python tools/manage_users.py remove --email a@b.com --purge    # delete user AND calls
```

`setup.mjs` does the same from a machine that has `DATABASE_URL`, and is the only
way to create the *first* admin before any token exists:

```bash
node setup.mjs --admin you@company.com --name "Your Name" --id your.id --password "..."
node setup.mjs --mint-token you@company.com --label laptop
node setup.mjs --list
```

Either way, never `insert` into `users` by hand: the password has to be hashed,
and a row with no `password_hash` cannot sign in at all.

## How sign-in works

Email plus password, checked against the `users` table. On success the phone is
given a long-lived token and never asks again until it is revoked.

- **Passwords** are hashed with scrypt (salted, cost parameters stored alongside
  the hash so they can be raised later without invalidating anyone). The plain
  text is never stored, logged or returned.
- **Tokens** are stored only as SHA-256 hashes, so a leak of the database cannot
  be replayed as a login.
- **Unknown email, wrong password and deactivated account** all return the same
  message and burn roughly the same amount of CPU, so the endpoint cannot be used
  to work out who has an account.

What it deliberately does *not* do: there is no email verification, password
reset flow, or rate limiting. Resets go through an admin. If brute forcing ever
becomes a concern, the place to add attempt limiting is `login.js`.

## Duplicate uploads

Every row carries a `call_key`: a SHA-256 of the local number, the other party,
the timestamp, the duration and the type, computed on the phone. `call_key` has a
unique index and inserts upsert on it, so someone uploading "last 30 days" every
week never double-counts. The key deliberately excludes the contact name, which
can appear later once a number is saved.

## Limits worth knowing

- Vercel's Hobby tier is **non-commercial use only**. For company use you need
  Pro. The code runs unchanged on Cloudflare Workers or Render if you would
  rather not pay.
- Vercel caps a request body at about 4.5 MB. The app sends 500 rows per batch,
  roughly 150 KB, so there is plenty of headroom.
- `POST /api/calls` rejects more than 1000 rows in one request.
- **`DELETE /api/users?...&purge=true` is irreversible** — it removes the person
  and cascades to every call they uploaded. Without `purge` it only deactivates.
- The CLI needs `--scope dexter17` to deploy, since the project lives under that
  team rather than the personal account.

## v4: mobile + PIN sign-in, tracking, recordings

New columns and the `recordings` table are added automatically on the first
request after deploying (see `ensureSchema` in `api/_lib.js`).

**PINs.** App v4 signs in with the mobile number in `users.phone_number` and a 4
digit PIN the admin sets. Without a PIN that person cannot sign in to v4 (v3 email
sign-in keeps working).

```bash
node setup.mjs --user a@b.com --phone 9876543210 --pin 1234
node setup.mjs --pins pins.csv        # "mobile,pin" per line
```

Or with an admin token: `POST /api/users {"email": "...", "pin": "1234"}`.

**Recordings on Google Drive.** Android does not let apps record calls, so the
phone's own auto call recording must be on; the app finds that file after each
tracked call and uploads it straight to Drive.

1. Google Cloud console → create a service account, make a JSON key.
2. Google Drive → create a **Shared Drive** (service accounts have no storage of
   their own), add the service account's email as *Content manager*, make a
   folder inside it and copy the folder id from its URL.
3. Vercel → project settings → Environment variables:
   `GDRIVE_SA_JSON` = the whole JSON key file, `GDRIVE_FOLDER_ID` = the folder id.
   Redeploy. `/api/health` then shows `"recordings_storage": true`.

Until this is set, calls still sync and the app shows "Recording storage is not
set up yet".

## v5: profile, 7-day view, in-app updates, Google Sheet

**`GET /api/me`** (device token) — the agent's details and what the server has
from them: last upload time, today's and the last 7 days' calls. The app's
profile and header read it after every upload.

**In-app updates.** `public/app/version.json` names the newest APK and its
SHA-256. The app checks it on open (every 4 hours at most, or "Check for
update" in the profile), downloads the APK, verifies the hash and opens
Android's installer. To release:

```bash
# bump versionCode/versionName in app/AndroidManifest.xml, then
ANDROID_HOME=... KEYSTORE=release.p12 KEY_ALIAS=calldetails KS_PASS=... \
  build/release.sh "One line on what changed"
cd backend && npx vercel --prod
```

The release key (`release.p12`) and its password are **not** in git. Lose them
and no phone can be updated again without uninstalling, so keep the backup safe.
v5.0 is the first build signed with it: phones on v4.x uninstall once and
install v5.0 from the download page; after that every update arrives in the app.

**Google Sheet.** Admin page → *Create the sheet*. It is made in the recordings
Drive folder with the same Google connection, so the **Google Sheets API** must
be enabled in that Google Cloud project. Tabs: *Agent Summary* (per Agent ID
totals, connected, hang-up, today, 7 days — formulas, always current), *Daily*,
and *Calls* (one row per call, appended by the backend; do not edit or sort it
by hand). Every upload copies new calls (at most once per 15 s); *Sync now*
forces it. `calls.sheet_synced_at` tracks what is copied, so nothing is lost if
Google is down. Hang-up = every call with no talk time.
