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

-- Meta Conversions API match data. client_ip/client_user_agent are stored
-- ONLY when marketing_consent is true (the API enforces this on save); the
-- daily purge cron nulls client_ip/client_user_agent/fbp/fbc once
-- fb_sent_at (or created_at) is older than 190 days, and the admin
-- DELETE /api/admin/facebook/booking/{id}/match-data action clears them
-- immediately for one booking. The booking row itself is deleted with the
-- booking. fb_status tracks the server Lead event: not_sent -> sent/failed,
-- or skipped when the booking is too old (>7 days) for Meta to accept.
alter table public.bookings add column if not exists marketing_consent boolean not null default false;
alter table public.bookings add column if not exists consent_at timestamptz;
alter table public.bookings add column if not exists fb_event_id text;
alter table public.bookings add column if not exists fbp text;
alter table public.bookings add column if not exists fbc text;
alter table public.bookings add column if not exists client_ip text;
alter table public.bookings add column if not exists client_user_agent text;
alter table public.bookings add column if not exists fb_status text not null default 'not_sent';
alter table public.bookings add column if not exists fb_sent_at timestamptz;
alter table public.bookings add column if not exists fb_last_error text;

alter table public.bookings drop constraint if exists bookings_fb_status_check;
alter table public.bookings add constraint bookings_fb_status_check
  check (fb_status in ('not_sent', 'sent', 'failed', 'skipped'));

comment on column public.bookings.client_ip is 'Raw client IP for Meta matching; stored only when marketing_consent is true, nulled after 190 days by the daily cron.';
comment on column public.bookings.client_user_agent is 'Raw user agent for Meta matching; stored only when marketing_consent is true, nulled after 190 days by the daily cron.';
comment on column public.bookings.fbp is 'Meta _fbp cookie value when provided; nulled with the other match identifiers after 190 days or via the admin match-data delete.';
comment on column public.bookings.fb_status is 'Meta Lead send state: not_sent, sent, failed, or skipped (too old to send).';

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
-- settings
-- =========================================================================

-- Key/value admin settings. Facebook keys: fb_pixel_id (Meta pixel id),
-- fb_mode ('off' | 'manual' | 'auto'), fb_test_event_code (Events Manager
-- test code). The Conversions API access token is NEVER stored here; it
-- lives only in the META_CAPI_TOKEN environment variable on the server.
create table if not exists public.settings (
  key text primary key,
  value text not null default '',
  updated_at timestamptz not null default now()
);

comment on table public.settings is 'Admin key/value settings (fb_pixel_id, fb_mode off/manual/auto, fb_test_event_code; gtm_container_id, gtm_server_url, gtm_measurement_id). Never holds secrets: the Meta token lives only in META_CAPI_TOKEN env and the GA4 API secret only in GTM_API_SECRET env.';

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
-- facebook_events
-- =========================================================================

-- Log of every Meta Conversions API attempt (auto, manual admin send, test
-- sends, and too-old skips). payload holds HASHED user_data plus event meta
-- only -- never raw PII -- and response holds events_received/fbtrace_id.
-- booking_id is uuid because bookings.id is uuid; set null keeps the log
-- readable after a booking is deleted. Rows older than 190 days are deleted
-- by the daily purge cron.
create table if not exists public.facebook_events (
  id bigserial primary key,
  ts timestamptz not null default now(),
  booking_id uuid references public.bookings(id) on delete set null,
  event_name text not null,
  event_id text,
  source text not null,
  status text not null,
  payload jsonb not null default '{}'::jsonb,
  response jsonb not null default '{}'::jsonb,
  error text
);

alter table public.facebook_events drop constraint if exists facebook_events_source_check;
alter table public.facebook_events add constraint facebook_events_source_check
  check (source in ('browser', 'server', 'simulated'));

alter table public.facebook_events drop constraint if exists facebook_events_status_check;
alter table public.facebook_events add constraint facebook_events_status_check
  check (status in ('sent', 'failed', 'skipped', 'simulated'));

create index if not exists facebook_events_ts_idx on public.facebook_events (ts);
create index if not exists facebook_events_booking_id_idx on public.facebook_events (booking_id);

comment on table public.facebook_events is 'Meta Conversions API attempt log; hashed payload only, purged after 190 days.';

-- =========================================================================
-- contact_messages
-- =========================================================================

-- Messages from the public contact form. Deliberately minimal: only the name,
-- the message body, the form language and the optional WhatsApp number are
-- stored. No IP, user agent, cookie or email is accepted or written (the API
-- enforces this).
create table if not exists public.contact_messages (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  updated_at timestamptz,
  name text not null,
  message text not null,
  lang text,
  status text not null default 'new'
);

-- Upgrade path for databases created before the optional WhatsApp number was
-- collected. Stored as digits only; NULL when the customer leaves it blank.
alter table public.contact_messages add column if not exists whatsapp text;

-- Drop-then-add so the script is safe to re-run, like the other tables.
alter table public.contact_messages drop constraint if exists contact_messages_status_check;
alter table public.contact_messages add constraint contact_messages_status_check
  check (status in ('new', 'read', 'archived'));

create index if not exists contact_messages_created_at_idx on public.contact_messages (created_at);
create index if not exists contact_messages_status_idx on public.contact_messages (status);

comment on table public.contact_messages is 'Messages from the public contact form; the optional WhatsApp number is stored only because the customer provides it so the shop can reply. No IP, user agent, or cookie data is stored.';

-- =========================================================================
-- Row Level Security
-- =========================================================================

alter table public.bookings enable row level security;
alter table public.booking_events enable row level security;
alter table public.admins enable row level security;
alter table public.rate_limits enable row level security;
alter table public.analytics_events enable row level security;
alter table public.settings enable row level security;
alter table public.facebook_events enable row level security;
alter table public.contact_messages enable row level security;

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
  date_trunc('day', ts at time zone 'America/New_York')::date as day,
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
  extract(dow from (ts at time zone 'America/New_York'))::integer as dow,
  extract(hour from (ts at time zone 'America/New_York'))::integer as hour,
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

comment on view public.analytics_daily is 'Pageviews and unique visitors per shop-local day (America/New_York).';
comment on view public.analytics_geo is 'Pageviews and uniques by Vercel country/region/city.';
comment on view public.analytics_sources is 'Pageviews and uniques by UTM and referrer host.';
comment on view public.analytics_pages is 'Pageviews and uniques by path.';
comment on view public.analytics_devices is 'Pageviews and uniques by device, browser and OS.';
comment on view public.analytics_funnel is 'Per-event counts, visitors and sessions for funnel steps.';
comment on view public.analytics_heatmap is 'Pageviews by shop-local day of week (0=Sunday) and hour (America/New_York).';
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
-- Analytics aggregate functions (stage 2)
-- =========================================================================

-- Parameterized range functions backing GET /api/admin/analytics/*. The API
-- passes dates/limits as named JSON arguments (PostgREST binds them as
-- parameters; nothing is string-built into SQL) and the functions themselves
-- are bounded: explicit LIMITs for every list and a capped visitor timeline.
-- Ranges are inclusive shop-timezone calendar days [p_start, p_end] in p_tz:
-- bounds are local-midnight instants converted via AT TIME ZONE p_tz (so DST
-- transition days are 23/25 hours), day buckets and the heatmap dow/hour are
-- shop-local, and the API enforces a span of at most 190 days. Visits are
-- pageviews. Functions run with invoker rights (the Postgres default), are
-- revoked from public/anon/authenticated, and are EXECUTE-granted to
-- service_role only, so the anon/authenticated keys cannot call them and raw
-- rows never leave the database except the deliberately bounded
-- single-visitor timeline.
-- Drop the pre-timezone overloads so re-running replaces, not duplicates.
drop function if exists public.analytics_summary_range(date, date);
drop function if exists public.analytics_timeseries_range(date, date);
drop function if exists public.analytics_geo_range(date, date, integer);
drop function if exists public.analytics_sources_range(date, date, integer);
drop function if exists public.analytics_pages_range(date, date, integer);
drop function if exists public.analytics_devices_range(date, date, integer);
drop function if exists public.analytics_funnel_range(date, date);
drop function if exists public.analytics_heatmap_range(date, date);
drop function if exists public.analytics_visitors_range(date, date, integer, integer);
drop function if exists public.analytics_visitor_range(uuid, date, date);
drop function if exists public.analytics_visitor_events_range(uuid, date, date, integer);

create or replace function public.analytics_summary_range(p_start date, p_end date, p_tz text default 'America/New_York')
returns table (
  visits bigint,
  visitors bigint,
  sessions bigint,
  bookings bigint,
  previous_visits bigint,
  previous_visitors bigint,
  previous_sessions bigint,
  previous_bookings bigint
)
language sql stable
set search_path = public
as $$
  with bounds as (
    select
      (p_start::timestamp at time zone p_tz) as cur_lo,
      ((p_end + 1)::timestamp at time zone p_tz) as cur_hi,
      ((p_start - ((p_end - p_start) + 1))::timestamp at time zone p_tz) as prev_lo,
      (p_start::timestamp at time zone p_tz) as prev_hi
  ),
  cur as (
    select
      count(*) filter (where e.event = 'pageview') as visits,
      count(distinct e.visitor_id) filter (where e.event = 'pageview') as visitors,
      count(distinct e.session_id) filter (where e.event = 'pageview') as sessions
    from public.analytics_events e, bounds b
    where e.ts >= b.cur_lo and e.ts < b.cur_hi
  ),
  prev as (
    select
      count(*) filter (where e.event = 'pageview') as visits,
      count(distinct e.visitor_id) filter (where e.event = 'pageview') as visitors,
      count(distinct e.session_id) filter (where e.event = 'pageview') as sessions
    from public.analytics_events e, bounds b
    where e.ts >= b.prev_lo and e.ts < b.prev_hi
  )
  select
    cur.visits,
    cur.visitors,
    cur.sessions,
    (select count(*) from public.bookings bk, bounds b where bk.created_at >= b.cur_lo and bk.created_at < b.cur_hi) as bookings,
    prev.visits as previous_visits,
    prev.visitors as previous_visitors,
    prev.sessions as previous_sessions,
    (select count(*) from public.bookings bk, bounds b where bk.created_at >= b.prev_lo and bk.created_at < b.prev_hi) as previous_bookings
  from cur, prev;
$$;

create or replace function public.analytics_timeseries_range(p_start date, p_end date, p_tz text default 'America/New_York')
returns table (day date, visits bigint, uniques bigint)
language sql stable
set search_path = public
as $$
  select
    day_series.day::date as day,
    coalesce(count(e.id) filter (where e.event = 'pageview'), 0) as visits,
    coalesce(count(distinct e.visitor_id) filter (where e.event = 'pageview'), 0) as uniques
  from generate_series(p_start::timestamp, p_end::timestamp, interval '1 day') as day_series(day)
  left join public.analytics_events e
    on e.ts >= (day_series.day at time zone p_tz)
    and e.ts < ((day_series.day + interval '1 day') at time zone p_tz)
  group by day_series.day
  order by day_series.day;
$$;

create or replace function public.analytics_geo_range(p_start date, p_end date, p_limit integer default 100, p_tz text default 'America/New_York')
returns table (
  country text,
  region text,
  city text,
  lat numeric(6,2),
  lng numeric(6,2),
  visits bigint,
  uniques bigint
)
language sql stable
set search_path = public
as $$
  select
    e.country,
    e.region,
    e.city,
    (array_agg(e.lat order by e.ts desc) filter (where e.lat is not null))[1] as lat,
    (array_agg(e.lng order by e.ts desc) filter (where e.lng is not null))[1] as lng,
    count(*) as visits,
    count(distinct e.visitor_id) as uniques
  from public.analytics_events e
  where e.event = 'pageview'
    and e.ts >= (p_start::timestamp at time zone p_tz)
    and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
  group by e.country, e.region, e.city
  order by visits desc, country asc nulls last, region asc nulls last, city asc nulls last
  limit least(greatest(coalesce(p_limit, 100), 1), 500);
$$;

create or replace function public.analytics_sources_range(p_start date, p_end date, p_limit integer default 100, p_tz text default 'America/New_York')
returns table (source text, medium text, campaign text, visits bigint, uniques bigint)
language sql stable
set search_path = public
as $$
  select
    e.utm_source as source,
    e.utm_medium as medium,
    e.utm_campaign as campaign,
    count(*) as visits,
    count(distinct e.visitor_id) as uniques
  from public.analytics_events e
  where e.event = 'pageview'
    and e.ts >= (p_start::timestamp at time zone p_tz)
    and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
  group by e.utm_source, e.utm_medium, e.utm_campaign
  order by visits desc, source asc nulls last, medium asc nulls last, campaign asc nulls last
  limit least(greatest(coalesce(p_limit, 100), 1), 500);
$$;

create or replace function public.analytics_pages_range(p_start date, p_end date, p_limit integer default 100, p_tz text default 'America/New_York')
returns table (path text, visits bigint, uniques bigint)
language sql stable
set search_path = public
as $$
  select
    e.path,
    count(*) as visits,
    count(distinct e.visitor_id) as uniques
  from public.analytics_events e
  where e.event = 'pageview'
    and e.ts >= (p_start::timestamp at time zone p_tz)
    and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
  group by e.path
  order by visits desc, path asc
  limit least(greatest(coalesce(p_limit, 100), 1), 500);
$$;

create or replace function public.analytics_devices_range(p_start date, p_end date, p_limit integer default 100, p_tz text default 'America/New_York')
returns table (browser text, os text, device text, visits bigint, uniques bigint)
language sql stable
set search_path = public
as $$
  select
    e.browser,
    e.os,
    e.device,
    count(*) as visits,
    count(distinct e.visitor_id) as uniques
  from public.analytics_events e
  where e.event = 'pageview'
    and e.ts >= (p_start::timestamp at time zone p_tz)
    and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
  group by e.browser, e.os, e.device
  order by visits desc, browser asc nulls last, os asc nulls last, device asc nulls last
  limit least(greatest(coalesce(p_limit, 100), 1), 500);
$$;

create or replace function public.analytics_funnel_range(p_start date, p_end date, p_tz text default 'America/New_York')
returns table (id text, step_count bigint)
language sql stable
set search_path = public
as $$
  with steps(id, step_count) as (
    select 'visit', count(distinct e.visitor_id)
    from public.analytics_events e
    where e.event = 'pageview'
      and e.ts >= (p_start::timestamp at time zone p_tz)
      and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
    union all
    select 'quote_started', count(distinct e.visitor_id)
    from public.analytics_events e
    where e.event = 'quote_start'
      and e.ts >= (p_start::timestamp at time zone p_tz)
      and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
    union all
    select 'quote_result', count(distinct e.visitor_id)
    from public.analytics_events e
    where e.event = 'quote_result'
      and e.ts >= (p_start::timestamp at time zone p_tz)
      and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
    union all
    select 'booking_opened', count(distinct e.visitor_id)
    from public.analytics_events e
    where e.event = 'booking_open'
      and e.ts >= (p_start::timestamp at time zone p_tz)
      and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
    union all
    select 'booking_submitted', count(distinct e.visitor_id)
    from public.analytics_events e
    where e.event = 'booking_submit'
      and e.ts >= (p_start::timestamp at time zone p_tz)
      and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
    union all
    select 'confirmed', count(*)
    from public.bookings b
    where b.status = 'confirmed'
      and b.created_at >= (p_start::timestamp at time zone p_tz)
      and b.created_at < ((p_end + 1)::timestamp at time zone p_tz)
    union all
    select 'completed', count(*)
    from public.bookings b
    where b.status = 'completed'
      and b.created_at >= (p_start::timestamp at time zone p_tz)
      and b.created_at < ((p_end + 1)::timestamp at time zone p_tz)
  )
  select steps.id, steps.step_count
  from steps
  order by case steps.id
    when 'visit' then 0
    when 'quote_started' then 1
    when 'quote_result' then 2
    when 'booking_opened' then 3
    when 'booking_submitted' then 4
    when 'confirmed' then 5
    when 'completed' then 6
  end;
$$;

create or replace function public.analytics_heatmap_range(p_start date, p_end date, p_tz text default 'America/New_York')
returns table (dow integer, hour integer, visits bigint)
language sql stable
set search_path = public
as $$
  with hits as (
    select
      extract(dow from (e.ts at time zone p_tz))::integer as dow,
      extract(hour from (e.ts at time zone p_tz))::integer as hour,
      count(*) as visits
    from public.analytics_events e
    where e.event = 'pageview'
      and e.ts >= (p_start::timestamp at time zone p_tz)
      and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
    group by 1, 2
  )
  select gen_d.dow, gen_h.hour, coalesce(hits.visits, 0) as visits
  from generate_series(0, 6) as gen_d(dow)
  cross join generate_series(0, 23) as gen_h(hour)
  left join hits
    on hits.dow = gen_d.dow and hits.hour = gen_h.hour
  order by gen_d.dow, gen_h.hour;
$$;

create or replace function public.analytics_visitors_range(p_start date, p_end date, p_limit integer default 20, p_offset integer default 0, p_tz text default 'America/New_York')
returns table (
  visitor_id uuid,
  ip_masked text,
  country text,
  region text,
  city text,
  first_seen timestamptz,
  last_seen timestamptz,
  pages_viewed bigint,
  source text,
  device text,
  booked boolean
)
language sql stable
set search_path = public
as $$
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
      or exists (
        select 1
        from public.bookings b
        where b.visitor_id = e.visitor_id
          and b.created_at >= (p_start::timestamp at time zone p_tz)
          and b.created_at < ((p_end + 1)::timestamp at time zone p_tz)
      )
    ) as booked
  from public.analytics_events e
  where e.ts >= (p_start::timestamp at time zone p_tz)
    and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
  group by e.visitor_id
  order by last_seen desc, visitor_id asc
  limit least(greatest(coalesce(p_limit, 20), 1), 500)
  offset greatest(coalesce(p_offset, 0), 0);
$$;

create or replace function public.analytics_visitor_range(p_visitor_id uuid, p_start date, p_end date, p_tz text default 'America/New_York')
returns table (
  visitor_id uuid,
  ip_masked text,
  country text,
  region text,
  city text,
  first_seen timestamptz,
  last_seen timestamptz,
  pages_viewed bigint,
  source text,
  device text,
  booked boolean
)
language sql stable
set search_path = public
as $$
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
      or exists (
        select 1
        from public.bookings b
        where b.visitor_id = e.visitor_id
          and b.created_at >= (p_start::timestamp at time zone p_tz)
          and b.created_at < ((p_end + 1)::timestamp at time zone p_tz)
      )
    ) as booked
  from public.analytics_events e
  where e.visitor_id = p_visitor_id
    and e.ts >= (p_start::timestamp at time zone p_tz)
    and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
  group by e.visitor_id;
$$;

create or replace function public.analytics_visitor_events_range(p_visitor_id uuid, p_start date, p_end date, p_limit integer default 500, p_tz text default 'America/New_York')
returns table (
  ts timestamptz,
  event text,
  path text,
  browser text,
  os text,
  device text,
  country text,
  region text,
  city text,
  ip_masked text,
  extra jsonb
)
language sql stable
set search_path = public
as $$
  select
    e.ts,
    e.event,
    e.path,
    e.browser,
    e.os,
    e.device,
    e.country,
    e.region,
    e.city,
    e.ip_masked,
    e.extra
  from public.analytics_events e
  where e.visitor_id = p_visitor_id
    and e.ts >= (p_start::timestamp at time zone p_tz)
    and e.ts < ((p_end + 1)::timestamp at time zone p_tz)
  order by e.ts asc, e.id asc
  limit least(greatest(coalesce(p_limit, 100), 1), 500);
$$;

comment on function public.analytics_summary_range(date, date, text) is 'Admin analytics: current vs previous-period totals for a shop-timezone day range.';
comment on function public.analytics_timeseries_range(date, date, text) is 'Admin analytics: per-day pageviews and uniques for a shop-timezone day range.';
comment on function public.analytics_geo_range(date, date, integer, text) is 'Admin analytics: top geos by pageviews in a UTC day range.';
comment on function public.analytics_sources_range(date, date, integer, text) is 'Admin analytics: top UTM sources by pageviews in a UTC day range.';
comment on function public.analytics_pages_range(date, date, integer, text) is 'Admin analytics: top paths by pageviews in a UTC day range.';
comment on function public.analytics_devices_range(date, date, integer, text) is 'Admin analytics: top browser/OS/device by pageviews in a UTC day range.';
comment on function public.analytics_funnel_range(date, date, text) is 'Admin analytics: funnel step counts (distinct visitors; bookings for confirmed/completed).';
comment on function public.analytics_heatmap_range(date, date, text) is 'Admin analytics: pageviews by shop-local day-of-week and hour.';
comment on function public.analytics_visitors_range(date, date, integer, integer, text) is 'Admin analytics: paginated visitor aggregates for a shop-timezone day range.';
comment on function public.analytics_visitor_range(uuid, date, date, text) is 'Admin analytics: one visitor aggregate in a UTC day range.';
comment on function public.analytics_visitor_events_range(uuid, date, date, integer, text) is 'Admin analytics: bounded event timeline for one visitor in a UTC day range.';

revoke all on function public.analytics_summary_range(date, date, text) from public;
revoke all on function public.analytics_timeseries_range(date, date, text) from public;
revoke all on function public.analytics_geo_range(date, date, integer, text) from public;
revoke all on function public.analytics_sources_range(date, date, integer, text) from public;
revoke all on function public.analytics_pages_range(date, date, integer, text) from public;
revoke all on function public.analytics_devices_range(date, date, integer, text) from public;
revoke all on function public.analytics_funnel_range(date, date, text) from public;
revoke all on function public.analytics_heatmap_range(date, date, text) from public;
revoke all on function public.analytics_visitors_range(date, date, integer, integer, text) from public;
revoke all on function public.analytics_visitor_range(uuid, date, date, text) from public;
revoke all on function public.analytics_visitor_events_range(uuid, date, date, integer, text) from public;

revoke all on function public.analytics_summary_range(date, date, text) from anon, authenticated;
revoke all on function public.analytics_timeseries_range(date, date, text) from anon, authenticated;
revoke all on function public.analytics_geo_range(date, date, integer, text) from anon, authenticated;
revoke all on function public.analytics_sources_range(date, date, integer, text) from anon, authenticated;
revoke all on function public.analytics_pages_range(date, date, integer, text) from anon, authenticated;
revoke all on function public.analytics_devices_range(date, date, integer, text) from anon, authenticated;
revoke all on function public.analytics_funnel_range(date, date, text) from anon, authenticated;
revoke all on function public.analytics_heatmap_range(date, date, text) from anon, authenticated;
revoke all on function public.analytics_visitors_range(date, date, integer, integer, text) from anon, authenticated;
revoke all on function public.analytics_visitor_range(uuid, date, date, text) from anon, authenticated;
revoke all on function public.analytics_visitor_events_range(uuid, date, date, integer, text) from anon, authenticated;

grant execute on function public.analytics_summary_range(date, date, text) to service_role;
grant execute on function public.analytics_timeseries_range(date, date, text) to service_role;
grant execute on function public.analytics_geo_range(date, date, integer, text) to service_role;
grant execute on function public.analytics_sources_range(date, date, integer, text) to service_role;
grant execute on function public.analytics_pages_range(date, date, integer, text) to service_role;
grant execute on function public.analytics_devices_range(date, date, integer, text) to service_role;
grant execute on function public.analytics_funnel_range(date, date, text) to service_role;
grant execute on function public.analytics_heatmap_range(date, date, text) to service_role;
grant execute on function public.analytics_visitors_range(date, date, integer, integer, text) to service_role;
grant execute on function public.analytics_visitor_range(uuid, date, date, text) to service_role;
grant execute on function public.analytics_visitor_events_range(uuid, date, date, integer, text) to service_role;

-- =========================================================================
-- End of schema
-- =========================================================================
