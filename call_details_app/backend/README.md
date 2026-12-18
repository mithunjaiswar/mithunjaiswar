# Call Details backend

A small Vercel project: email + password sign-in, call log ingest into Postgres,
and admin user management. No framework, one dependency.

| endpoint | who can call it | what it does |
| --- | --- | --- |
| `POST /api/auth/login` | anyone | `{email, password, device}` → a device token |
| `POST /api/calls` | a device token | `{device, rows[]}` → upserts calls, ignoring repeats |
| `GET /api/calls` | a device token | query by `from`, `to`, `agent`; `format=csv` for a file |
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
