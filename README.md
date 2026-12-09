# Gulf Standard auto detailing template

One-shop auto detailing template for Tampa. Static HTML/CSS/JS built from data/site.js, no runtime framework. Run `npm run build` (Node 18+), then serve the folder with any static server (e.g. `python3 -m http.server`). Generated files are committed.

Booking backend:
a) Run the SQL: create a Supabase project, open the SQL Editor, paste supabase/schema.sql and run it. RLS is enabled with no public policies; only the server function writes, with the service role key.
b) Add env vars in Vercel (names only, never values): SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, and optionally TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID. These belong in Project Settings > Environment Variables (or a local .env for `vercel dev`); .env files are gitignored and only .env.example is committed.
c) Demo mode: without SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY, POST /api/book returns { ok: true, demo: true } and the booking page shows "Demo mode: nothing was saved". Nothing is ever faked as saved.
d) How to test: run `vercel dev` if the CLI is available and open http://localhost:3000/booking.html, or test the handler directly with node and mocked req/res. Submit a request, check the demo note or the new row in Supabase, and try an invalid phone and a date outside the next 14 days.
