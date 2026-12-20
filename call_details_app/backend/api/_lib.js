import crypto from 'node:crypto';
import { neon } from '@neondatabase/serverless';

/**
 * Neon's HTTP driver rather than a pooled TCP client: serverless functions come
 * and go constantly, and a normal pool exhausts Postgres connections fast.
 *
 * Built on first use, not at import: setup.mjs imports this module for the
 * password helpers before it has had a chance to read .env.local, and a client
 * constructed at import time would throw before that could happen.
 */
let client = null;

function db() {
  if (!client) {
    if (!process.env.DATABASE_URL) {
      throw new Error('DATABASE_URL is not set');
    }
    client = neon(process.env.DATABASE_URL);
  }
  return client;
}

/**
 * Usable as a tagged template: sql`select ...`.
 *
 * sql.raw(text) runs a statement built as a plain string, which the driver has
 * no API for - it only accepts tagged templates, so one is faked here. It exists
 * for the schema migration and must never be handed anything derived from user
 * input: unlike the tagged form, nothing is parameterised.
 */
export const sql = Object.assign(
  (...args) => db()(...args),
  {
    raw(text) {
      const strings = [text];
      strings.raw = [text];
      return db()(strings);
    },
    transaction: (...args) => db().transaction(...args),
  },
);

export function hashToken(token) {
  return crypto.createHash('sha256').update(String(token)).digest('hex');
}

// ------------------------------------------------------------------ passwords
// scrypt from node's own crypto, so there is still nothing to install. Cost
// parameters are stored alongside the hash, which lets them be raised later
// without invalidating everyone's existing password.
const SCRYPT = { N: 16384, r: 8, p: 1, keylen: 32, maxmem: 64 * 1024 * 1024 };

export function hashPassword(password) {
  const salt = crypto.randomBytes(16);
  const key = crypto.scryptSync(String(password), salt, SCRYPT.keylen, SCRYPT);
  return ['scrypt', SCRYPT.N, SCRYPT.r, SCRYPT.p,
    salt.toString('hex'), key.toString('hex')].join('$');
}

/** Constant time, and never throws on a malformed or missing stored value. */
export function verifyPassword(password, stored) {
  try {
    if (!stored || typeof stored !== 'string') return false;
    const parts = stored.split('$');
    if (parts.length !== 6 || parts[0] !== 'scrypt') return false;
    const [, N, r, p, saltHex, keyHex] = parts;
    const expected = Buffer.from(keyHex, 'hex');
    const key = crypto.scryptSync(String(password), Buffer.from(saltHex, 'hex'),
      expected.length, { N: +N, r: +r, p: +p, maxmem: SCRYPT.maxmem });
    return key.length === expected.length && crypto.timingSafeEqual(key, expected);
  } catch {
    return false;
  }
}

/**
 * Burns roughly the same time as a real check. Without this, an unknown email
 * answers noticeably faster than a known one with a wrong password, which leaks
 * who has an account.
 */
export function burnPasswordTime(password) {
  try {
    crypto.scryptSync(String(password || ''), Buffer.alloc(16), SCRYPT.keylen, SCRYPT);
  } catch {
    /* ignore */
  }
}

export function newToken() {
  return crypto.randomBytes(32).toString('hex');
}

export function json(res, status, payload) {
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.status(status).send(JSON.stringify(payload));
}

/** Vercel usually parses JSON for us, but not for every content type. */
export async function readJson(req) {
  if (req.body && typeof req.body === 'object') return req.body;
  if (typeof req.body === 'string' && req.body.length) {
    try {
      return JSON.parse(req.body);
    } catch {
      return null;
    }
  }
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  if (!chunks.length) return null;
  try {
    return JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } catch {
    return null;
  }
}

/**
 * Resolves the caller from their bearer token.
 * @returns the user row plus token id, or null when the token is no good.
 */
export async function authenticate(req) {
  const header = req.headers.authorization || '';
  if (!header.startsWith('Bearer ')) return null;
  const token = header.slice(7).trim();
  if (!token) return null;

  const rows = await sql`
    select t.id as token_id, u.id, u.email, u.name, u.agent_id, u.is_admin
      from device_tokens t
      join users u on u.id = t.user_id
     where t.token_hash = ${hashToken(token)}
       and t.revoked = false
       and u.is_active = true
     limit 1`;
  if (!rows.length) return null;

  // Best effort: a failed heartbeat must never fail the request itself.
  try {
    await sql`update device_tokens set last_seen_at = now() where id = ${rows[0].token_id}`;
  } catch {
    /* ignore */
  }
  return rows[0];
}

export function methodNotAllowed(res, allowed) {
  res.setHeader('Allow', allowed.join(', '));
  json(res, 405, { error: 'method_not_allowed', allowed });
}

/**
 * Columns and tables added after the first release. Run once per cold start, so
 * the live database picks them up on the first request after a deploy without
 * anyone running a migration by hand. Every statement is idempotent.
 */
let schemaReady = null;
export function ensureSchema() {
  if (!schemaReady) {
    schemaReady = (async () => {
      // Cheap check first: the alters below take a lock even when they do nothing.
      const have = await sql`
        select (select count(*)::int from information_schema.columns
                 where table_name = 'users' and column_name in ('pin_hash', 'failed_logins', 'locked_until', 'desktop_seen_at'))
             + (select count(*)::int from information_schema.columns
                 where table_name = 'calls' and column_name in ('tracked', 'sheet_synced_at'))
             + (select count(*)::int from information_schema.tables
                 where table_name in ('recordings', 'app_settings', 'dispositions', 'leads', 'call_requests')) as n`;
      if (have[0] && have[0].n === 11) return;
      await sql.raw('alter table users add column if not exists pin_hash text');
      await sql.raw('alter table users add column if not exists failed_logins integer not null default 0');
      await sql.raw('alter table users add column if not exists locked_until timestamptz');
      await sql.raw('alter table calls add column if not exists tracked boolean not null default false');
      // Google Sheet mirror: null until the row has been appended to the sheet.
      await sql.raw('alter table calls add column if not exists sheet_synced_at timestamptz');
      await sql.raw('create index if not exists calls_sheet_pending_idx on calls (id) where sheet_synced_at is null');
      await sql.raw(`create table if not exists recordings (
          id            bigserial primary key,
          user_id       integer     not null references users (id) on delete cascade,
          call_key      text        not null unique,
          file_name     text,
          size_bytes    bigint,
          drive_file_id text,
          status        text        not null default 'started',
          created_at    timestamptz not null default now(),
          uploaded_at   timestamptz)`);
      await sql.raw('create index if not exists recordings_user_idx on recordings (user_id)');
      await sql.raw(`create table if not exists app_settings (
          key        text primary key,
          value      text not null,
          updated_at timestamptz not null default now())`);
      // What the agent picked after a call placed from the app (v5.3).
      await sql.raw(`create table if not exists dispositions (
          call_key     text        primary key,
          user_id      integer     not null references users (id) on delete cascade,
          disposition  text        not null,
          promise_date date,
          amount       numeric(12, 2),
          right_number text,
          created_at   timestamptz not null default now(),
          updated_at   timestamptz not null default now())`);
      await sql.raw('create index if not exists dispositions_user_idx on dispositions (user_id)');
      // Desktop dashboard (v5.4): leads to call, and calls asked for from the desktop.
      await sql.raw('alter table users add column if not exists desktop_seen_at timestamptz');
      await sql.raw(`create table if not exists leads (
          id               bigserial   primary key,
          user_id          integer     not null references users (id) on delete cascade,
          phone            text        not null,
          name             text,
          city             text,
          pending_amount   numeric(12, 2),
          notes            text,
          follow_up        date,
          last_disposition text,
          last_call_at     timestamptz,
          calls_count      integer     not null default 0,
          created_by       integer,
          created_at       timestamptz not null default now(),
          updated_at       timestamptz not null default now(),
          unique (user_id, phone))`);
      await sql.raw(`create table if not exists call_requests (
          id           bigserial   primary key,
          user_id      integer     not null references users (id) on delete cascade,
          lead_id      bigint      references leads (id) on delete set null,
          phone        text        not null,
          name         text,
          status       text        not null default 'pending',
          message      text,
          call_key     text,
          connected    boolean,
          duration_sec integer,
          created_at   timestamptz not null default now(),
          picked_at    timestamptz,
          done_at      timestamptz)`);
      await sql.raw('create index if not exists call_requests_user_idx on call_requests (user_id, id desc)');
    })().catch((e) => { schemaReady = null; throw e; });
  }
  return schemaReady;
}

/** The last ten digits, so +91 98xxx, 098xxx and 98xxx all compare equal. */
export function phoneDigits(value) {
  const d = String(value || '').replace(/\D/g, '');
  return d.length >= 10 ? d.slice(-10) : '';
}
