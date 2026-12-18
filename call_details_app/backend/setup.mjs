/**
 * One-shot database setup: creates the tables, adds the first admin, and can mint
 * a token for analysis from a laptop.
 *
 *   node setup.mjs --schema
 *   node setup.mjs --admin you@company.com --name "Your Name" --id your.id --password "..."
 *   node setup.mjs --user  a@b.com --name "A B" --id a.b --password "..."
 *   node setup.mjs --user  a@b.com --password "a new one"        (reset only)
 *   node setup.mjs --user  a@b.com --phone 98xxxxxxxx --pin 1234   (app v4 sign-in)
 *   node setup.mjs --pins pins.csv     one "mobile,pin" per line, matched by mobile
 *   node setup.mjs --mint-token you@company.com --label "analysis laptop"
 *   node setup.mjs --list
 *
 * DATABASE_URL comes from the environment or from backend/.env.local.
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { sql, hashPassword, ensureSchema, phoneDigits } from './api/_lib.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));

function loadEnv() {
  if (process.env.DATABASE_URL) return process.env.DATABASE_URL;
  const file = path.join(HERE, '.env.local');
  if (fs.existsSync(file)) {
    for (const line of fs.readFileSync(file, 'utf8').split(/\r?\n/)) {
      const t = line.trim();
      if (!t || t.startsWith('#') || !t.includes('=')) continue;
      const [k, ...rest] = t.split('=');
      if (k.trim() === 'DATABASE_URL') {
        return rest.join('=').trim().replace(/^["']|["']$/g, '');
      }
    }
  }
  console.error(
    'No DATABASE_URL found.\n' +
    'Put it in backend/.env.local as:\n' +
    '  DATABASE_URL=postgresql://user:pass@host/db?sslmode=require\n');
  process.exit(1);
}

// The shared client in _lib.js reads this, and only when it is first used.
process.env.DATABASE_URL = loadEnv();

function arg(name) {
  const i = process.argv.indexOf('--' + name);
  return i > -1 ? process.argv[i + 1] : null;
}
const has = (name) => process.argv.includes('--' + name);

/**
 * The HTTP driver runs one statement per call, so the file is split. Comment
 * lines go first because the examples in them contain semicolons.
 */
async function applySchema() {
  const raw = fs.readFileSync(path.join(HERE, 'schema.sql'), 'utf8');
  const stripped = raw
    .split(/\r?\n/)
    .filter((l) => !l.trim().startsWith('--'))
    .join('\n');
  const statements = stripped.split(';').map((s) => s.trim()).filter(Boolean);

  console.log(`applying ${statements.length} statements...`);
  for (const s of statements) {
    await sql.raw(s);
    console.log('  ok  ' + s.split(/\s+/).slice(0, 4).join(' ') + ' ...');
  }
  console.log('schema applied');
}

/**
 * Adds or updates someone. The password is hashed here and the plain text is
 * never sent to the database or written anywhere.
 *
 * Fields left off the command line keep whatever the row already had, so
 * "--user a@b.com --password new" is a password reset and nothing else.
 */
async function addUser(email, name, id, isAdmin, password, phone, pin) {
  const e = String(email).trim().toLowerCase();
  const hash = password ? hashPassword(password) : null;
  if (pin && !/^\d{4}$/.test(String(pin))) throw new Error('--pin must be 4 digits');
  const pinHash = pin ? hashPassword(String(pin)) : null;

  await sql`
    insert into users (email, name, agent_id, is_admin, password_hash, phone_number, pin_hash)
    values (${e}, ${name || ''}, ${id || ''}, ${!!isAdmin}, ${hash}, ${phone || ''}, ${pinHash})
    on conflict (email) do update
      set name          = coalesce(nullif(excluded.name, ''), users.name),
          phone_number  = coalesce(nullif(excluded.phone_number, ''), users.phone_number),
          pin_hash      = coalesce(excluded.pin_hash, users.pin_hash),
          agent_id      = coalesce(nullif(excluded.agent_id, ''), users.agent_id),
          is_admin      = excluded.is_admin or users.is_admin,
          password_hash = coalesce(excluded.password_hash, users.password_hash),
          is_active     = true`;

  const rows = await sql`
    select password_hash is not null as has_password from users where lower(email) = ${e}`;
  const ready = rows.length && rows[0].has_password;
  console.log(`${isAdmin ? 'admin' : 'user'} ready: ${e}`
    + (password ? '  (password set)' : '')
    + (ready ? '' : '  -- WARNING: no password yet, they cannot sign in'));
}

/** Sets PINs from a "mobile,pin" file. Each mobile must match exactly one active user. */
async function setPins(file) {
  const lines = fs.readFileSync(file, 'utf8').split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  let ok = 0;
  for (const line of lines) {
    const [rawPhone, rawPin] = line.split(',').map((x) => (x || '').trim());
    const phone = phoneDigits(rawPhone);
    if (!phone || !/^\d{4}$/.test(rawPin || '')) {
      if (!/mobile|phone/i.test(line)) console.log(`  skip (bad line): ${rawPhone}`);
      continue;
    }
    const rows = await sql`
      update users set pin_hash = ${hashPassword(rawPin)}, failed_logins = 0, locked_until = null
       where right(regexp_replace(coalesce(phone_number, ''), '\\D', '', 'g'), 10) = ${phone}
         and is_active = true
       returning email`;
    if (rows.length === 1) ok += 1;
    else console.log(`  ${rows.length ? 'MORE THAN ONE user has' : 'no user has'} mobile ${phone}`);
  }
  console.log(`PINs set: ${ok} of ${lines.length} lines`);
}

/** Mints a token for a laptop, so analysis does not need a phone to sign in. */
async function mintToken(email, label) {
  const e = String(email).trim().toLowerCase();
  const rows = await sql`select id from users where lower(email) = ${e} and is_active = true`;
  if (!rows.length) {
    console.error(`no active user ${e} - add them first with --user or --admin`);
    process.exit(1);
  }
  const token = crypto.randomBytes(32).toString('hex');
  const hash = crypto.createHash('sha256').update(token).digest('hex');
  await sql`
    insert into device_tokens (user_id, token_hash, device_label)
    values (${rows[0].id}, ${hash}, ${label || 'laptop'})`;
  console.log('\nToken (shown once - store it, it cannot be recovered):\n');
  console.log('  ' + token + '\n');
  console.log('Put it in %USERPROFILE%\\.config\\call_logs.env as:');
  console.log('  CALL_LOGS_TOKEN=' + token);
}

async function list() {
  const users = await sql`
    select email, name, agent_id, is_admin, is_active,
           password_hash is not null as has_password, pin_hash is not null as has_pin,
           phone_number
      from users order by email`;
  console.log('\nusers   (x = deactivated, ! = no PIN so cannot sign in to app v4)');
  for (const u of users) {
    const flag = !u.is_active ? 'x' : (u.has_pin ? ' ' : '!');
    console.log(`  ${flag} ${u.email}  ${u.phone_number || ''}  ${u.name || ''}  ${u.agent_id || ''}`
      + (u.is_admin ? '  [admin]' : ''));
  }
  const devices = await sql`
    select u.email, t.device_label, t.created_at, t.last_seen_at, t.revoked
      from device_tokens t join users u on u.id = t.user_id
     order by t.created_at desc limit 20`;
  console.log('\ndevices');
  if (!devices.length) console.log('  (none yet)');
  for (const d of devices) {
    console.log(`  ${d.revoked ? 'x' : ' '} ${d.email}  ${d.device_label || ''}`
      + `  seen ${d.last_seen_at || 'never'}`);
  }
  const calls = await sql`select count(*)::int as n from calls`;
  console.log(`\ncalls stored: ${calls[0].n}\n`);
}

try {
  if (has('schema')) await applySchema();
  await ensureSchema();
  if (arg('admin')) {
    await addUser(arg('admin'), arg('name'), arg('id'), true, arg('password'), arg('phone'), arg('pin'));
  }
  if (arg('user')) {
    await addUser(arg('user'), arg('name'), arg('id'), false, arg('password'), arg('phone'), arg('pin'));
  }
  if (arg('pins')) await setPins(arg('pins'));
  if (arg('mint-token')) await mintToken(arg('mint-token'), arg('label'));
  if (has('list') || process.argv.length <= 2) await list();
} catch (e) {
  console.error('\nfailed:', e.message);
  process.exit(1);
}
