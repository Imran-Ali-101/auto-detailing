# Plan

A reusable one-shop website template for a premium auto detailing studio in Tampa, Florida.
Plain HTML, CSS and JavaScript. A small dependency-free Node script fills the static pages from
one data file. No framework, no runtime build, static hosting on Vercel.
All content is sample content. Phone numbers, addresses, hours, prices and reviews are placeholders and must be replaced per shop.

## Pages

1. `index.html` Home: short hero, three-step quick quote, the Tampa sun, rain and salt story, packages, reviews, service area, FAQ.
2. `services.html` What the studio does, explained for people who are not car people.
3. `gallery.html` Finished work and paint correction comparisons. Real photos added per shop.
4. `booking.html` Request form: service, vehicle, mobile or studio, time window, a date in the next two weeks, name, phone, optional email and notes. Posts to `api/index.py`, which saves to Supabase.
5. `contact.html` Address, hours, phone, WhatsApp, map.
6. `tracking.html` Track your car with a booking code

## Files

```text
/
├── public/                 generated static site, served by Vercel CDN
│   ├── index.html
│   ├── services.html
│   ├── gallery.html
│   ├── booking.html
│   ├── contact.html
│   ├── tracking.html
│   ├── admin/
│   ├── css/
│   │   ├── brand.css       generated from data/site.js
│   │   ├── tokens.css      semantic names, type scale, space, motion
│   │   ├── base.css        reset, typography, layout, focus, utilities
│   │   ├── components.css  header, nav, buttons, hero, quick quote, photo strip, footer, sticky bar
│   │   └── animations.css  motion rules and reduced-motion fallbacks
│   ├── js/
│   │   ├── main.js         Alpine state, language toggle, quick quote, Lucide, library init
│   │   ├── animations.js   GSAP + ScrollTrigger page load and scroll work
│   │   └── tailwind.config.js  generated from data/site.js
│   └── assets/
│       ├── favicon.svg
│       └── images/         local WebP hero and detail photos
├── data/
│   └── site.js             single source: shop facts, brand, photos, packages, reviews, UI labels
├── src/
│   ├── index.html          page template
│   └── partials/
│       └── brand-mark.svg
├── build.mjs               zero-dependency generator
├── package.json
├── .env.example            placeholder env var names, no values
├── api/
│   ├── index.py            FastAPI app: /api/bookings POST, /api/track/{code} GET, /api/config GET
│   └── site_data.json      generated: vehicle/service/package ids, tracking prefix, demo codes
├── scripts/
│   └── dev.py              local dev server (serves public/ + /api)
├── supabase/
│   └── schema.sql          four tables: bookings, booking_events, admins, rate_limits; RLS on, no policies
├── tests/
├── vercel.json
├── CREDITS.md
├── README.md
├── REBRAND.md
├── PLAN.md
└── DESIGN.md
```

Tailwind Play CDN 3.4.17, Alpine.js 3.17.6, Lucide 1.88.0, GSAP 3.12.5 and ScrollTrigger
3.12.5, Swiper 14.5.0 and img-comparison-slider 8.0.7 are loaded from pinned CDN URLs. Fonts come
from Google Fonts. Photos are local files in `public/assets/images`.

## Single source of truth

`data/site.js` holds the shop name, tagline, description, headline, phone, WhatsApp number,
email, address, hours, service areas, packages, quote vehicles and price ranges, reviews, social
links, brand colours, fonts, photos, SEO copy and interface labels.

`npm run build` reads `data/site.js` and writes the generated HTML files in `public/`, plus
`public/css/brand.css` and `public/js/tailwind.config.js`. Templates live in `src/`; generated files
are committed, so the site works on any static host without running Node at request time. The
generated HTML contains real text, which keeps it readable without JavaScript and available to
search engines.

To rebrand the template, edit `data/site.js`, replace `public/assets/favicon.svg` and the photos in
`public/assets/images`, update `CREDITS.md`, then run the build. See `REBRAND.md` for the checklist.

## Build order

1. Foundation: tokens, base styles, header, footer, sticky mobile bar, home page shell, data layer and build script.
2. Hero: real photography, clear promise, call and WhatsApp actions, quote request.
3. Quick quote: vehicle type, service, price range from `data/site.js`, then Book this or Send on
   WhatsApp with the choices carried forward. No email required to see a range.
4. Signature moment: the pinned Sun, Rain and Salt photo story.
5. Packages: three clear options, with a ceramic coating toggle.
6. Before and after slider.
7. Reviews, service area, FAQ.
8. Services, gallery, contact, booking pages.
9. Language toggle: English and Spanish across all copy.

## Signature moment: Sun, Rain and Salt

One short pinned chapter after "How we work": three real photos, one at a time, scrubbed by
ordinary scroll. Sun is a warm car in late light, Rain is water on a car window, Salt is a
coastal road where sea air reaches parked cars.
Each scene pairs a 3 to 5 word headline, one plain sentence about what Tampa does to a car, and
one "What helps" line that points at polish, sealant or ceramic, and a regular rinse.
Desktop pins a 280vh stage and crossfades photo, text and tint with GSAP ScrollTrigger; a Sun,
Rain and Salt button row jumps to any scene.
Mobile keeps the same content as three stacked scenes with quiet reveals, because a pinned
scrub under a thumb plus the fixed action bar feels heavy at 390px.
No JS or reduced motion: the same stacked scenes, no pin, every photo and line visible.
Photos are local WebP under 150 KB with credits in `CREDITS.md`; the tint shifts warm, cool and
sea green through palette tokens only.

## Content rules

- Sample content is written to be believable, never presented as measured fact.
- The 555 phone number, Sample Street address, prices and any reviews are clearly placeholders.
- No customer counts, years in business, awards or star ratings until the shop supplies them.
- Short screen copy ends without a full stop.
- Plain language. No ceramic chemistry, no telemetry, no car jargon without a translation.

## Not in this phase

Dark theme. The token layer keeps a slot for dark mode. Analytics (first-party consent, beacon, admin dashboard and retention cron) is shipped; see Progress.

## Progress

### Done

- Sun, Rain and Salt pinned stage recomposed: the heading moved inside the stage and now shares the
  page's left line at every width, the stage is exactly `100svh - var(--header-h)` with
  `--header-h` padding and scroll margin, the photo fills 55 to 60 percent of the width and the full
  stage height, the copy is vertically centred beside it, and the indicator buttons sit at the
  bottom. No more oversized beige card with a small photo floating in empty space.
- "What helps" is now body size: sentence-case label at 600 and the line itself at 17px, both in
  ink instead of faint grey.
- The pin now runs only at `(min-width: 1024px) and (min-height: 640px) and (hover: hover) and
  (pointer: fine)` with motion allowed. `js/animations.js` and `css/components.css` carry the same
  query text. Phones in desktop-site mode (about 980px), tablets and short landscape windows get
  the stacked scenes.
- Checked all three scenes at 1440x900, 1280x800, 1024x768, 900x700, 768x1024, 390x844 and
  1280x560 in Playwright: pin on only at the first three, no clipped copy, no header overlap, no
  horizontal overflow in the story. The pass also caught a 16px hero overflow at 900px, fixed by
  giving `.intro-panel` an explicit 100% width.
- Quick quote cards now hold their own layout. Flex, gap, padding, min-height, border and radius
  live in `components.css`; Tailwind only drives hover, press, `aria-pressed` colour and motion.
  The cards keep their shape if the Play CDN is slow or blocked.
- Removed the quick quote eyebrow. The hero kicker is the only uppercase label left; badge, step
  counter, price label, includes label and hero caption are sentence case.
- Replaced the dark hood close-up with a whole red convertible in low coastal light. New local
  file `hero-coastal-sunset.webp`, 1600 by 2000, credit in `CREDITS.md`.
- Replaced the cold grey droplet photo with warm rain on a vintage hood. New local file
  `warm-rain-hood.webp`, 1000 by 1250, credit in `CREDITS.md`.
- Checked both fixes at 390px and 1280px in Playwright, including selected quote state, step 3
  pricing and the three-photo strip with real content loaded.
- Added the before/after frame between "How we work" and the photo strip. It uses the pinned
  `img-comparison-slider`, a 44px paper handle, sentence-case Before and After tags, a keyboard-
  operable `role="slider"` with live `aria-valuenow`/`aria-valuetext` in EN and ES, and a one-time
  6% nudge that is skipped under reduced motion. Vertical swipes still scroll the page.
- New local files `compare-before.webp` and `compare-after.webp`, 1600 by 1067, 3:2, with credits
  in `CREDITS.md`. The pair is two different cars and is labelled "Sample photos, not a customer's
  car." The caption and the sample note avoid claiming one car's result.
- Before/after frame: the dark outline was the copper focus ring, not a border. The component
  focuses itself on pointerdown, so Chrome kept a 2px copper ring after every drag. A pointer press
  now sets `data-pointer-focus` and suppresses the ring until the next key press or blur. The frame
  also gained the 1px `--line-strong` hairline DESIGN.md calls for. The sample note moved directly
  under the frame, above the caption and the "See more results" link. Checked at 390px and 1280px
  with mouse, keyboard focus and reduced motion.
- Packages: three cards (Essential, Signature, Ultimate) with a ceramic coating toggle. Signature
  is the recommended choice, shown first on mobile. Toggle is a real `<button role="switch">` with
  `aria-checked`. When on, prices, one line per card, Book links and WhatsApp messages update with
  a plain sentence about Tampa sun, rain and salt. GSAP animates the price change. All structure in
  `components.css`. Checked at 390px and 1280px with mouse, keyboard, language toggle and reduced
  motion.
- Reviews: Swiper-driven carousel, one review at a time, prev/next arrows, clickable dots, live
  aria-labels. Every review labelled "Sample review". No invented totals or counts.
- Service area: chips for Tampa, South Tampa, Hyde Park, Westchase, Brandon + mobile-service line.
  Lazy-loaded OpenStreetMap iframe of Tampa area (no API key).
- FAQ: 5 native `<details>` accordions, real answers, exclusive open, keyboard operable, chevron
  rotates. All text in `data/site.js` with EN/ES, generated by the build.
- FAQ fix: native marker hidden, custom plus/minus icon (two bars in positioned box), min-height 56px
  tap target, space between divider and answer, CSS-only smooth open/close via
  interpolate-size/::details-content with instant reduced-motion fallback. Tested open, close,
  keyboard, EN/ES at 390px and 1280px.
- Home section order: hero, quick quote, how we work, Sun/Rain/Salt story, photo strip,
  before/after, packages, reviews, service area, FAQ, footer.
- Reviews: "Sample review" badge hugs its text (`align-self: flex-start`); pagination dots are 24px
  hit targets with small visual dot.
- Service area: single attribution under map (the OSM embed renders its own), quiet "Open in Google
  Maps" text link added below the map.
- Packages: description-line min-height removed on mobile so the card stacks tighter; fixed
  three-line minimum only at the desktop grid breakpoint for equal-height alignment.
- FAQ fix: native marker hidden, custom plus/minus icon (two bars in positioned box), min-height 56px tap target, space between divider and answer, CSS-only smooth open/close via interpolate-size/::details-content with instant reduced-motion fallback. Tested open, close, keyboard, EN/ES at 390px and 1280px.
- Sun, Rain and Salt story added after "How we work": three scenes with local WebP photos (25, 130
  and 47 KB), a 3 to 5 word headline, one plain Tampa sentence and a "What helps" line tied to
  polish, sealant or ceramic, and a rinse. Text and photo paths in `data/site.js` in EN and ES.
- Desktop (900px and up, motion allowed) pins a 280vh stage and scrubs with GSAP ScrollTrigger:
  photo crossfade with a slight scale, the copy clears before the next copy arrives, tint shifts
  warm, cool, sea green from palette tokens. The Sun, Rain and Salt buttons are real buttons that
  jump to a scene and keep `aria-pressed` in step with the scrub.
- Mobile decision: at 390px the story is three stacked scenes with quiet reveals, no pin. A pinned
  scrub under a thumb plus the fixed action bar felt heavy, and the stacked scenes read in one pass.
  No JS and `prefers-reduced-motion` fall back to the same stacked layout with every line visible.
- Tested in Playwright at 390px and 1280px: pin on and off across a resize, reduced-motion toggle,
  scrub frames, button and keyboard jumps, copper focus ring, EN/ES labels, no horizontal overflow.
  Photo crop widened from 0.89 to 1.13 after the first visual pass.

- Story controls: the Sun, Rain and Salt chips are hidden everywhere the pin does not run (phones,
  tablets, desktop-site mode, reduced motion) and come back inside the same pinned media query.
  "See packages" and Book now share one 44px row, vertically centred: the underline hugs the words
  instead of the tap target, and the row wraps cleanly at 390px in EN and ES.
- Header at desktop-site width (about 980px): the header is now exactly `--header-h` tall including
  its hairline, so sticky offsets meet it with no seam. Removed the global
  `scroll-behavior: smooth`, which made the sticky header's contents lag behind its background
  during anchor scrolls (the Call button appeared detached and page text showed in the header
  band). Lucide icons keep an 18px inline-block fallback and are redrawn after Alpine starts.
- Multi-page build: shared head, header, footer, mobile bar, scripts, map card and before/after
  frame live as HTML partials. `build.mjs` renders every `src/*.html` with a per-page scope from
  `data.pages`, sets the current nav item and gives each page its own title, description and Open
  Graph tags. Library CSS and JS load only on pages that use them.
- `services.html`: four services in plain words (wash and interior, paint polish, ceramic coating,
  interior deep clean), each with who it is for, an included list, one warm photo, a From price
  from the same service data as the quote, and a Book this link carrying `?service=`. Closes with
  "Not sure what you need?" to the home quick quote. The quick quote now offers the fourth service
  too, in a 2 by 2 grid on desktop.
- `gallery.html`: before/after frame once at the top, then a 1/2/3-column masonry of the nine sample
  photos. GLightbox 3.3.1 (pinned CDN) provides keyboard arrows, Escape, touch swipe, bilingual
  captions and a 48px close control. Everything is lazy.
- `contact.html`: address, hours, tap-to-call, WhatsApp, email, the same lazy OpenStreetMap embed
  with one attribution and an Open in Google Maps link, and the service-area chips. The message
  form validates name and message with field-level errors, then opens a prefilled WhatsApp message;
  a mailto link is the second option. It never claims to have sent anything, and the mobile bar
  clears the submit.
- `booking.html`: first shipped as a placeholder page ("Booking is coming next") with call,
  WhatsApp, contact and quote links, so no nav or package link 404s. It is now the request form
  described below.
- Alt text is now bilingual too: every photo carries `alt` and `altEs`, the language toggle swaps
  the attribute, and the gallery lightbox description follows it.
- Docs updated: DESIGN covers the inner pages, the gallery library and the story controls;
  REBRAND lists what to replace per page; CREDITS includes the interior-cleaning photo.
- Contact hours rows are an aligned two-column grid now: the day column keeps an 84px minimum with a
  12px gap, and the rule is more specific than `.contact-card p`, so EN and ES times line up instead
  of wrapping apart.
- The wash and interior service photo is now `interior-cleaning.webp`, 1400 by 788: a hand vacuuming
  a tan leather interior, from Wikimedia Commons under CC BY-SA 4.0, credit Juanacosta84.
  `wash-service.webp` was deleted; the other service photos are unchanged.
- Gallery page carries one sample note, the compare-slider line under the before/after frame. The
  intro note and its `pages.gallery.note` key are gone.
- `booking.html` is a real request form: service and vehicle selects, mobile or studio and
  time-window radio cards, a native date input limited to the next 14 days in `America/New_York`
  with closed days rejected, name, phone, optional email and notes, a hidden honeypot, inline EN and
  ES errors, a success panel with a prefilled Confirm on WhatsApp button and a demo note when
  nothing was saved, an error panel with Call and WhatsApp fallbacks, and a loading submit. The
  fixed mobile bar never covers the submit. The earlier Vercel Node function backed it with server-side validation, a honeypot, a per-instance rate limit, a Supabase REST insert and a demo response when the Supabase vars were missing. FastAPI in `api/index.py` replaced it.
  
  
  
  `supabase/schema.sql` creates `public.bookings` with check constraints, RLS and no public
  policies.

### Next

- Replace the sample phone, address, prices, reviews and photos before a real launch.
- Have a native speaker review the Spanish copy once content is final. The lightbox chrome still
  uses GLightbox's built-in English labels (close, previous, next).

### Done (backend migration)

- Migrated from Vercel Node function (`api/book.js`) to FastAPI at `api/index.py`
- Four Supabase tables: `bookings`, `booking_events`, `admins`, `rate_limits` with RLS enabled, no public policies
- Demo mode: without SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY, returns seeded demo orders
- Rate limit: best-effort read-modify-write in DB (per instance, not shared quota)
- Pytest suite: 41 tests in `tests/test_api.py`
- Script `scripts/dev.py` for local phone testing
- Security headers via `vercel.json`
- Python 3.12 from `.python-version`
- Dependencies in `requirements.txt` and `requirements-dev.txt`

### Done (tracking UI)

- `tracking.html` with stepper, timeline and demo chips
- Home page track strip before FAQ
- Booking success shows tracking code with Copy and Track link
- Nav and footer link "Track your car"
- Playwright checks for tracking page

### Done (deploy structure)

- Static site moved to public/ so Vercel serves it from the CDN and only /api/* reaches FastAPI; local dev serves public/ too (scripts/dev.py).

### Done (preview dashboard)

- Client-side preview for the admin, replacing the earlier server-side demo login plan. The API keeps no demo credentials.
- `preview` block in `data/site.js`: `enabled` (default true), `portfolioUrl`, `idleMs`.
- One admin data adapter with LIVE (`/api/admin/*`) and PREVIEW (`gs_preview_v1` localStorage) implementations; all admin pages share the same UI code.
- Versioned preview store with separate sections, seeded with 14 sample orders across every status, timeline events and GS-DEMO codes. Status moves, notes and estimated dates follow the server's event rules.
- Preview banner, PREVIEW badge, welcome dialog, sidebar portfolio link, reset and sign-in actions on every admin page. Password change is unavailable in preview; sign out exits preview.
- Tracking resolves GS-DEMO codes from the preview store in the same browser. Real codes never read local storage.
- Public preview card after 60s of visible time, once per session and suppressed for 24h after dismissal, with no focus steal, Escape to close, reduced-motion support and no admin-page display.
- Playwright coverage at 390 and 1280 for preview entry, seeded orders, persistence, reset, tracking, the welcome dialog, the 60-second card via the clock API, zero admin API calls and `preview.enabled=false`.

### Done (analytics)

- **Backend.** `analytics_events` table (RLS on, no policies, service role only) with indexes on
  `ts`, `visitor_id` and `event`; `bookings.visitor_id` (nullable) links a booking to its analytics
  visitor for the funnel. `POST /api/t` same-origin JSON beacon (Origin check, 120/min/IP in-memory
  rate limit, always 204, demo/no-Supabase accepts and drops). Enrichment: Vercel geo (city
  RFC3986-decoded), `user-agents` parsing, language, referrer host, UTM, path. Full IP never stored:
  masked IP for display plus daily-salted SHA-256 of IP and UA (`ANALYTICS_SALT`, rotated daily;
  no hashes when unset). Bots, admin visits and prefetches ignored. Raw events retained 190 days,
  purged by daily Vercel Cron (`0 4 * * *`, `GET /api/cron/analytics-purge`, `CRON_SECRET` bearer).
- **Public consent and tracking.** Consent banner on public pages (EN/ES), equal-weight
  Accept/Decline, choice in `localStorage` `gs_consent` (`granted`/`denied`), changeable via footer
  "Privacy choices" and `privacy.html`. GPC/DNT counts as Decline (no banner, `denied` saved; GPC
  note shown and Accept hidden when opened via Privacy choices). Nothing collected before consent.
  After Accept: `gs_analytics_vid` + `gs_analytics_session` (30-minute inactivity). Events:
  `pageview`, `click_call`, `click_whatsapp`, `quote_start`, `quote_result`, `booking_open`,
  `booking_submit`, `track_lookup` (clicks send a fixed descriptor only). `privacy.html` and consent
  copy live in `data/site.js` (sample text to review with a lawyer).
- **Admin dashboard.** `/admin/analytics.html` with admin-auth, no-store/noindex endpoints under
  `/api/admin/analytics/` (`summary`, `timeseries`, `geo`, `sources`, `pages`, `devices`, `funnel`,
  `heatmap`, `visitors`, `visitors/{uuid}`; validated 7d/30d/6m/custom ranges, UTC, previous-period
  comparison). Range switcher, five stat tiles with change arrows, Chart.js 4.6.2 line chart, funnel
  with drop-off, ranked locations plus Leaflet 1.9.4/OpenStreetMap map, top pages, sources/UTM,
  devices doughnut, browser/OS tables, 7x24 heatmap, visitors table (masked IP/location/device/
  source/booked badge) with timeline modal, pagination, CSV export, skeleton/empty/error states,
  EN/ES, mobile-first tables-as-cards. CDN-pinned Chart.js/Leaflet on this page only.
- **Preview seed and tests.** Preview reads ~6 months of deterministic synthetic events (2837,
  mulberry32 fixed seed) from the local preview store via the same adapter with a sample-data note;
  nothing sent to a server in preview. Pytest: 185 passing at the analytics backend commit (consent-
  independent server rules, bot filter, masking, salt rotation/missing salt, validation, retention
  auth, aggregates, admin auth). Playwright: `tests/e2e/analytics-consent.spec.js` (consent
  accept/decline, GPC, no pre-consent requests, post-consent events, privacy page) plus preview
  dashboard specs.
- **Config.** New env vars: `ANALYTICS_SALT` (long random string; required for hashing) and
  `CRON_SECRET` (protects the purge endpoint).

### Done (Facebook)

- Facebook Pixel and consent gating implemented (loads only after `gs_consent = granted`, GPC/DNT decline respected)
- Server Conversions API integration with Graph API v27.0, token from `META_CAPI_TOKEN` env var only
- Settings table (`fb_pixel_id`, `fb_mode`, `fb_test_event_code`) and bookings with `fb_status`, `fb_event_id`, `fbp`, `fbc`
- Normalization and SHA-256 hashing pipeline (email, phone, name, city, state, ZIP, country, external_id)
- Auto mode sends Lead after consented booking; Meta failure does not fail the booking
- Admin page `/admin/facebook.html` with five tabs: Overview, What Meta needs, Customers, Events log, Setup
- Preview/demo uses deterministic sample customers/events; nothing leaves the browser
- Pytest: normalization/hash vectors, consent gating, event_id propagation, token never in response/log, too-old handling, auto/manual flows with mocked Meta, auth/CSRF (257 passing)
- Playwright: `tests/e2e/facebook.spec.js` (five tabs in preview, no admin API calls in preview, send flow, payload modal, mocked live API, 401 redirect)

### Done (GTM)

- Consent-gated GTM container implemented (loads only after `gs_consent = granted`, GPC/DNT decline respected)
- Browser GTM (`public/js/gtm.js`) pushes dataLayer events mirroring analytics: `consent_update`, `pageview`, `click_call`, `click_whatsapp`, `booking_open`, `quote_start`, `quote_result`, `booking_submit` (with `event_id`), `track_lookup` (with `has_code`)
- Revoking consent removes the GTM script, clears dataLayer and deletes `_ga`/`_ga_*` cookies
- Server-side GA4 forwarding via Measurement Protocol: `pageview` → `page_view`, other names unchanged, `client_id` = `visitor_id`, up to 10 scalar extras, `page_location`, `page_referrer`, `language`, `engagement_time_msec`, UTM parameters
- Forwarding posts to `<gtm_server_url>/g/collect` (configured) or `https://www.google-analytics.com/mp/collect` (fallback), consent-gated with 2.5s timeout, never changes the 204 beacon or fails a booking
- Survives adblockers because the send is server-side
- Settings table keys: `gtm_container_id`, `gtm_server_url`, `gtm_measurement_id`
- GA4 API secret lives only as Vercel env var `GTM_API_SECRET` (UI shows set/not set, never in DB)
- Admin page `/admin/gtm.html` with connection status, settings form, Send test event button and how-it-works card; admin sidebar "Facebook" renamed to "Facebook Pixel", "Google Tag Manager" placed directly below
- Preview mode uses deterministic sample settings; nothing leaves the browser
- Pytest: 281 passing at the GTM backend commit (public config, settings validation, auth/CSRF, forwarding URL/payload with mocked transport, failure isolation, secret never in responses or logs)
- Playwright: `tests/e2e/gtm.spec.js` (admin page, consent gating, event forwarding, privacy)

### Done (round 1)

- Order detail timeline (admin) rebuilt as a vertical daisyUI timeline with dots, localized status
  labels, readable date/times and notes underneath; system notes hidden (legacy "Moved to <key>"
  notes and notes equal to STATUS_NOTES are filtered out); public tracking timeline got the same
  note filter and wrapping fixes; order dialog has a sticky header, scrollable body with safe-area
  bottom padding, and tables/fields wrap at 390px
- Docked preview circle moved to the bottom-right at every width (above the mobile bar below lg)
  with footer clearance padding; below lg it no longer sits over the mobile bar
- Privacy: fbp/fbc stored on booking only when marketing consent is true; consent banner and
  privacy page updated to state that Accept also allows Google Tag Manager/Google Analytics and
  Meta measurement/advertising, and that Decline loads none of them; new `gtm_server_forward`
  setting (default OFF) forwards analytics events server-side, must only be ON when the GTM
  container does not also send the same events to GA4 (double counting); GA4 Measurement Protocol
  payload notes: session_id and engagement_time_msec needed for standard reports, user_location
  (country_id, city, region_id when ISO) plus device (category, language, OS, browser, browser
  version) and timestamp_micros carry location/device/time so GA4 does not attribute visits to the
  server; full IP and raw user agent are deliberately not forwarded
- Shop timezone: `shop.timezone` in data/site.js (default America/New_York) now drives analytics
  day buckets, "New today", date ranges and CSV day grouping, with DST-correct bounds
- /api/health now reports booleans for the analytics_events, facebook_events and settings tables
  and for ANALYTICS_SALT, CRON_SECRET, META_CAPI_TOKEN and GTM_API_SECRET (set or not set, never
  values)
- Admin visual polish: responsive admin shell (slide-out drawer below 768px, icon-only rail at 768–1023px,
  full sidebar at 1024px+ with collapse toggle remembered in localStorage), daisyUI drawer caveat
  (no .drawer-open rule, implemented with Tailwind utilities), tinted alert/toast rows, small-screen
  Facebook modal fixes, preview banner with info toggle, and horizontal order-dialog timeline rows.



### Done (maps and layout)

- Google Maps embed now loads automatically with the page (lazy iframe); the 'Load map' button,
  click-to-load placeholder and 'Open in Google Maps' text link are gone; the address card stays.
  The iframe src is data/site.js map.embedUrl. Privacy: the page map is provided by Google Maps and
  loads when the page opens, while analytics, Facebook/Meta and Google Tag Manager stay strictly
  behind consent (Decline loads none of those). The floating preview circle's overlap guard covers
  the map/address card.
- Before/after slider: from 1024px up the frame is constrained to max width ~900px, 16:9, max
  height ~65vh so frame + caption + link fit on one screen; phones stay 4:3 full width. Same slider
  on gallery.html. Updated the Before/after paragraph to reflect the new constraint.
- HOME nav: a Home item now sits above Services in the desktop nav and mobile menu (EN Home / ES
  Inicio), and gets aria-current on the home page.
- ADMIN nav: menu items are vertically centered (icon, label and badge share the row centre).

### Known issues

- Tailwind Play CDN prints its production warning. Expected for this static template; a compiled
  stylesheet removes it without markup changes.
- Rate limit is best effort (read-modify-write race, per DB not per instance); allowed ids duplicated
  between data/site.js and api/index.py via api/site_data.json (generated, so the API reads the
  generated site_data.json and the values must stay in sync with data/site.js)
- The tracking page shows only the first name by design
- Demo notes in the timeline are English-only
- The Spanish copy still needs a native review
- Tailwind Play CDN warning
- Removed old Node mentions from backend

### "Not in this phase"

- Dark theme. The admin dashboard for the admins table is a next step - add it to Next.
