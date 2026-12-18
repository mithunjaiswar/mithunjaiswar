-- Call Details backend schema.
-- Run this once against your Postgres (Vercel Postgres / Neon) before deploying.

-- ---------------------------------------------------------------- users
-- The allowlist. Only emails in here can sign in from the app.
create table if not exists users (
    id          serial primary key,
    email          text     not null unique,
    -- Never the password itself: a salted scrypt hash, written by setup.mjs.
    password_hash  text,
    name        text,
    agent_id    text,
    -- Shown read-only in the app and written into my_number, so the person on
    -- the phone cannot quietly file their calls under someone else's number.
    phone_number text,
    is_active   boolean     not null default true,
    is_admin    boolean     not null default false,
    created_at  timestamptz not null default now()
);

-- Emails are compared case-insensitively, so store and match them folded.
create unique index if not exists users_email_lower_idx on users (lower(email));

-- -------------------------------------------------------- device tokens
-- One row per phone that has logged in. Only the hash is kept, never the
-- token itself, so a leak of this table cannot be used to sign in.
create table if not exists device_tokens (
    id           serial primary key,
    user_id      integer     not null references users (id) on delete cascade,
    token_hash   text        not null unique,
    device_label text,
    created_at   timestamptz not null default now(),
    last_seen_at timestamptz,
    revoked      boolean     not null default false
);

create index if not exists device_tokens_user_idx on device_tokens (user_id);

-- ---------------------------------------------------------------- calls
-- One row per call. call_key is a hash of the fields that identify a call,
-- computed on the phone, so re-uploading the same period is harmless.
create table if not exists calls (
    id            bigserial primary key,
    user_id       integer     not null references users (id) on delete cascade,
    call_key      text        not null unique,
    -- The true instant, used for ordering and any real time arithmetic.
    call_at       timestamptz not null,
    -- What the phone showed its owner: local date and local wall clock. Stored
    -- verbatim so the API returns exactly what the CSV export contains, rather
    -- than the same instant rendered in the database's timezone.
    call_date     date        not null,
    call_local    text,
    my_name       text,
    my_number     text,
    my_id         text,
    sim_slot      text,
    sim_name      text,
    contact_name  text,
    phone_number  text        not null,
    call_type     text        not null,
    call_category text        not null,
    call_duration integer     not null default 0,
    duration_hms  text,
    uploaded_at   timestamptz not null default now()
);

-- Kept separately as well so re-running this file upgrades an existing database
-- that was created before call_local existed.
alter table calls add column if not exists call_local text;
alter table users add column if not exists phone_number text;

create index if not exists calls_user_date_idx on calls (user_id, call_date desc);
create index if not exists calls_date_idx      on calls (call_date desc);
create index if not exists calls_my_id_idx     on calls (my_id);

-- ------------------------------------------------------------- your list
-- Add the people who are allowed to use the app. Repeat per person.
--
--   node setup.mjs --admin you@company.com --name "Your Name" --id your.id --password "..."
--   node setup.mjs --user  a@b.com --name "A B" --id a.b --password "..."
--
-- Passwords are hashed with scrypt before they are stored, so use setup.mjs
-- rather than inserting rows by hand - a row with no password_hash cannot sign in.
--
-- To take someone's access away:   update users set is_active = false where email = '...';
-- To log a lost phone out:         update device_tokens set revoked = true where user_id = ...;
-- To force a new password:         node setup.mjs --user a@b.com --password "new one" 
