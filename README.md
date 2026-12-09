# Gulf Standard auto detailing template

One-shop auto detailing template for Tampa. Static HTML/CSS/JS built from `data/site.js`, no runtime framework. Run `npm run build` (Node 18+). Generated files live in `public/` and are committed.

## Run locally

- Static pages only: serve `public/` with any static server (e.g. `python3 -m http.server --directory public`).
- Full stack (site + `/api/*`): `python3 scripts/dev.py` (serves `public/` and mounts the FastAPI app).

## API / backend

- FastAPI app: `api/index.py` (`/api/bookings` POST, `/api/track/{code}` GET, `/api/config` GET).
- Dependencies: `pip install -r requirements-dev.txt`
- Run the SQL from `supabase/schema.sql` for the Supabase tables: `bookings`, `booking_events`, `admins`, `rate_limits`.
- Env vars (names only, never committed): `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, optional `DEMO_MODE`, `SITE_ORIGIN`.

Demo mode: without `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` the API returns seeded sample orders and `{ ok: true, demo: true }`. The booking page shows "Demo mode: nothing was saved". Nothing is ever faked as saved.

## Deploy

Vercel serves `public/` from the CDN and routes `/api/*` to the FastAPI function in `api/index.py` (see `vercel.json`).

Run the tests: `python -m pytest`

Nav and footer link "Track your car".
