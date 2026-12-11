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

-- Analytics visitor link: the booking form sends the analytics visitor_id so a
-- booking can be joined to its analytics_events rows. Nullable, so existing
-- rows (and bookings made without analytics consent) stay valid.
alter table public.bookings add column if not exists visitor_id uuid;
create index if not exists bookings_visitor_id_idx on public.bookings (visitor_id);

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
-- analytics_events
-- =========================================================================

-- One row per accepted beacon (POST /api/t). Privacy by construction: no full
-- IP and no raw user agent are ever stored here, only ip_masked plus the
-- daily-salted ip_hash/ua_hash computed in api/index.py. Rows older than the
-- 190-day retention window are deleted by the daily purge cron.
create table if not exists public.analytics_events (
  id bigserial primary key,
  ts timestamptz not null default now(),
  visitor_id uuid not null,
  session_id uuid not null,
  event text not null,
  path text not null,
  referrer_host text,
  utm_source text,
  utm_medium text,
  utm_campaign text,
  country text,
  region text,
  city text,
  lat numeric(6,2),
  lng numeric(6,2),
  tz text,
  browser text,
  browser_version text,
  os text,
  device text,
  lang text,
  ip_masked text,
  ip_hash text,
  ua_hash text,
  consent text not null default 'granted',
  extra jsonb not null default '{}'::jsonb
);

create index if not exists analytics_events_ts_idx on public.analytics_events (ts);
create index if not exists analytics_events_visitor_id_idx on public.analytics_events (visitor_id);
create index if not exists analytics_events_event_idx on public.analytics_events (event);

comment on table public.analytics_events is 'Privacy-safe analytics beacon events; masked IP and daily-salted hashes only, purged after 190 days.';

-- =========================================================================
-- Row Level Security
-- =========================================================================

alter table public.bookings enable row level security;
alter table public.booking_events enable row level security;
alter table public.admins enable row level security;
alter table public.rate_limits enable row level security;
alter table public.analytics_events enable row level security;

-- No policies are created on purpose: the only writer is the server-side
-- function in api/index.py, which uses the service role key and bypasses RLS.
-- RLS stays enabled with no policies, so the anon/authenticated keys can read
-- and write nothing.

-- =========================================================================
-- Analytics aggregate views
-- =========================================================================

-- The dashboard reads these aggregates instead of raw analytics_events rows.
-- Visits below are pageviews. security_invoker means the caller's rights (and
-- RLS) apply to the underlying table; public/anon/authenticated get no access
-- at all, and only the server-side service role may select.
create or replace view public.analytics_daily with (security_invoker = true) as
select
  date_trunc('day', ts)::date as day,
  count(*) filter (where event = 'pageview') as visits,
  count(distinct visitor_id) filter (where event = 'pageview') as uniques
from public.analytics_events
group by 1;

create or replace view public.analytics_geo with (security_invoker = true) as
select
  country,
  region,
  city,
  count(*) filter (where event = 'pageview') as visits,
  count(distinct visitor_id) filter (where event = 'pageview') as uniques
from public.analytics_events
group by country, region, city;

create or replace view public.analytics_sources with (security_invoker = true) as
select
  utm_source,
  utm_medium,
  utm_campaign,
  referrer_host,
  count(*) filter (where event = 'pageview') as visits,
  count(distinct visitor_id) filter (where event = 'pageview') as uniques
from public.analytics_events
group by utm_source, utm_medium, utm_campaign, referrer_host;

create or replace view public.analytics_pages with (security_invoker = true) as
select
  path,
  count(*) as visits,
  count(distinct visitor_id) as uniques
from public.analytics_events
where event = 'pageview'
group by path;

create or replace view public.analytics_devices with (security_invoker = true) as
select
  device,
  browser,
  os,
  count(*) as visits,
  count(distinct visitor_id) as uniques
from public.analytics_events
where event = 'pageview'
group by device, browser, os;

create or replace view public.analytics_funnel with (security_invoker = true) as
select
  event as step,
  event,
  count(*) as events,
  count(distinct visitor_id) as visitors,
  count(distinct session_id) as sessions
from public.analytics_events
group by event;

create or replace view public.analytics_heatmap with (security_invoker = true) as
select
  extract(dow from ts)::integer as dow,
  extract(hour from ts)::integer as hour,
  count(*) as visits
from public.analytics_events
where event = 'pageview'
group by 1, 2;

create or replace view public.analytics_visitors with (security_invoker = true) as
select
  e.visitor_id,
  coalesce(
    (array_agg(e.ip_masked order by e.ts desc) filter (where e.ip_masked is not null and e.ip_masked <> ''))[1],
    ''
  ) as ip_masked,
  (array_agg(e.country order by e.ts desc) filter (where e.country is not null and e.country <> ''))[1] as country,
  (array_agg(e.region order by e.ts desc) filter (where e.region is not null and e.region <> ''))[1] as region,
  (array_agg(e.city order by e.ts desc) filter (where e.city is not null and e.city <> ''))[1] as city,
  min(e.ts) as first_seen,
  max(e.ts) as last_seen,
  count(*) filter (where e.event = 'pageview') as pages_viewed,
  coalesce(
    (array_agg(e.utm_source order by e.ts asc) filter (where e.utm_source is not null and e.utm_source <> ''))[1],
    (array_agg(e.referrer_host order by e.ts asc) filter (where e.referrer_host is not null and e.referrer_host <> ''))[1],
    'direct'
  ) as source,
  coalesce(
    (array_agg(e.device order by e.ts desc) filter (where e.device is not null and e.device <> ''))[1],
    'other'
  ) as device,
  (
    coalesce(bool_or(e.event = 'booking_submit'), false)
    or exists (select 1 from public.bookings b where b.visitor_id = e.visitor_id)
  ) as booked
from public.analytics_events e
group by e.visitor_id;

comment on view public.analytics_daily is 'Pageviews and unique visitors per day (UTC).';
comment on view public.analytics_geo is 'Pageviews and uniques by Vercel country/region/city.';
comment on view public.analytics_sources is 'Pageviews and uniques by UTM and referrer host.';
comment on view public.analytics_pages is 'Pageviews and uniques by path.';
comment on view public.analytics_devices is 'Pageviews and uniques by device, browser and OS.';
comment on view public.analytics_funnel is 'Per-event counts, visitors and sessions for funnel steps.';
comment on view public.analytics_heatmap is 'Pageviews by day of week (0=Sunday) and hour (UTC).';
comment on view public.analytics_visitors is 'One row per visitor: latest geo/IP mask, first/last seen, pages, source, device, booked flag.';

revoke all on public.analytics_daily, public.analytics_geo, public.analytics_sources,
  public.analytics_pages, public.analytics_devices, public.analytics_funnel,
  public.analytics_heatmap, public.analytics_visitors from public;
revoke all on public.analytics_daily, public.analytics_geo, public.analytics_sources,
  public.analytics_pages, public.analytics_devices, public.analytics_funnel,
  public.analytics_heatmap, public.analytics_visitors from anon, authenticated;
grant select on public.analytics_daily, public.analytics_geo, public.analytics_sources,
  public.analytics_pages, public.analytics_devices, public.analytics_funnel,
  public.analytics_heatmap, public.analytics_visitors to service_role;
grant select on public.analytics_events, public.bookings to service_role;

-- =========================================================================
-- End of schema
-- =========================================================================
