-- Auto Detailing — Booking and tracking schema
-- Run in the Supabase SQL editor (or via migration). Safe to re-run.

-- =========================================================================
-- bookings
-- =========================================================================

-- Customer booking requests. The server fills in tracking_code (GS-XXXX-XXXX)
-- per insert; estimated_ready is stamped later by staff.

create table if not exists public.bookings (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  tracking_code text,
  name text not null,
  phone text not null,
  email text,
  vehicle text not null,
  service text not null,
  package text,
  coating boolean not null default false,
  location_type text not null,
  preferred_date date not null,
  time_window text not null,
  notes text,
  status text not null default 'new',
  estimated_ready date,
  lang text
);

-- Upgrade path for tables created by the previous phase.
alter table public.bookings add column if not exists tracking_code text;
alter table public.bookings add column if not exists estimated_ready date;

create unique index if not exists bookings_tracking_code_key on public.bookings (tracking_code);

-- Client-supplied idempotency key: a retried submit with the same key returns
-- the original tracking code instead of inserting a second booking. Nullable,
-- so bookings without a key (and every existing row) stay valid. Postgres
-- allows many NULLs in a unique index, which is exactly what we want.
alter table public.bookings add column if not exists idempotency_key text;
create unique index if not exists bookings_idempotency_key_key on public.bookings (idempotency_key);

-- Value checks. Drop-then-add so the script is safe to re-run.
-- Map the old status set onto the new one before the constraint is replaced.
update public.bookings set status = 'completed' where status = 'done';

alter table public.bookings drop constraint if exists bookings_status_check;
alter table public.bookings add constraint bookings_status_check
  check (status in ('new', 'confirmed', 'checked_in', 'in_progress', 'quality_check', 'ready', 'completed', 'cancelled'));

alter table public.bookings drop constraint if exists bookings_vehicle_check;
alter table public.bookings add constraint bookings_vehicle_check
  check (vehicle in ('sedan', 'suv', 'truck'));

alter table public.bookings drop constraint if exists bookings_service_check;
alter table public.bookings add constraint bookings_service_check
  check (service in ('wash', 'polish', 'ceramic', 'interior'));

alter table public.bookings drop constraint if exists bookings_location_type_check;
alter table public.bookings add constraint bookings_location_type_check
  check (location_type in ('mobile', 'studio'));

alter table public.bookings drop constraint if exists bookings_time_window_check;
alter table public.bookings add constraint bookings_time_window_check
  check (time_window in ('morning', 'midday', 'afternoon'));

comment on table public.bookings is 'Booking requests submitted via the site, addressed by tracking code.';

-- =========================================================================
-- booking_events
-- =========================================================================

create table if not exists public.booking_events (
  id uuid primary key default gen_random_uuid(),
  booking_id uuid not null references public.bookings(id) on delete cascade,
  status text not null,
  note text,
  customer_visible boolean not null default true,
  created_at timestamptz not null default now(),
  changed_by text
);

alter table public.booking_events drop constraint if exists booking_events_status_check;
alter table public.booking_events add constraint booking_events_status_check
  check (status in ('new', 'confirmed', 'checked_in', 'in_progress', 'quality_check', 'ready', 'completed', 'cancelled'));

create index if not exists booking_events_booking_id_idx on public.booking_events (booking_id);

comment on table public.booking_events is 'Status timeline events for a booking, in chronological order.';

-- =========================================================================
-- admins
-- =========================================================================

create table if not exists public.admins (
  id uuid primary key default gen_random_uuid(),
  email text not null unique,
  password_hash text not null,
  token_version integer not null default 0,
  must_change_password boolean not null default true,
  created_at timestamptz not null default now()
);

comment on table public.admins is 'Staff admin accounts. Password hashes only; no seed rows are created.';

-- =========================================================================
-- rate_limits
-- =========================================================================

create table if not exists public.rate_limits (
  key text primary key,
  count integer not null default 0,
  window_start timestamptz not null default now()
);

comment on table public.rate_limits is 'Fixed-window abuse counters used by the API.';

-- =========================================================================
-- Admin & booking bookkeeping upgrades
-- =========================================================================

alter table public.bookings add column if not exists internal_notes text;
alter table public.bookings add column if not exists updated_at timestamptz;

alter table public.admins add column if not exists last_login_at timestamptz;

-- =========================================================================
-- Row Level Security
-- =========================================================================

alter table public.bookings enable row level security;
alter table public.booking_events enable row level security;
alter table public.admins enable row level security;
alter table public.rate_limits enable row level security;

-- No policies are created on purpose: the only writer is the server-side
-- function in api/index.py, which uses the service role key and bypasses RLS.
-- RLS stays enabled with no policies, so the anon/authenticated keys can read
-- and write nothing.

-- =========================================================================
-- End of schema
-- =========================================================================
