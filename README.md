# Gulf Standard auto detailing template

One-shop auto detailing template for Tampa. Static HTML/CSS/JS built from data/site.js, no runtime framework. Run `npm run build` (Node 18+), then serve the folder with any static server (e.g. `python3 -m http.server`). Generated files are committed.

API: FastAPI at api/index.py
Dependencies: `pip install -r requirements-dev.txt`
Local dev: `python3 scripts/dev.py`
Run the SQL from supabase/schema.sql for Supabase bookings table, booking_events, admins, rate_limits.

Env vars (names only, never committed): SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, optional DEMO_MODE, SITE_ORIGIN.

Demo mode: without SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY the API returns seeded sample orders and `{ ok: true, demo: true }`. The booking page shows "Demo mode: nothing was saved". Nothing is ever faked as saved.

Run the tests: `python -m pytest`

Nav and footer link "Track your car".
