-- Auto Detailing — Booking requests schema
-- Run in Supabase SQL editor (or via migration). Re-runnable.

create table if not exists public.bookings (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  name text not null,
  phone text not null,
  email text,
  vehicle text not null check (vehicle in ('sedan', 'suv', 'truck')),
  service text not null check (service in ('wash', 'polish', 'ceramic', 'interior')),
  package text,
  coating boolean not null default false,
  location_type text not null check (location_type in ('mobile', 'studio')),
  preferred_date date not null,
  time_window text not null check (time_window in ('morning', 'midday', 'afternoon')),
  notes text,
  status text not null default 'new' check (status in ('new', 'confirmed', 'done', 'cancelled')),
  lang text,
  user_agent text
);

alter table public.bookings enable row level security;

-- No public policies are created on purpose: the only writer is the server-side
-- Vercel function, which uses the service role key and bypasses RLS.
-- With RLS enabled and no policies, anon/authenticated keys can read/write nothing.

comment on table public.bookings is 'Booking requests submitted via the site.';

-- Optional: set defaults / tweaks here. Safe to re-run.
