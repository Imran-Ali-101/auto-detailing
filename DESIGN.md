# Design

## Direction

Calm, sunlit, local. The reference is a photographer's light test taped to a studio wall, not a
car forum and not a SaaS landing page. One large photograph carries the light; everything else is
quiet type on a warm off-white page. The studio writes and speaks like a person.

Three things should be recognisable at a glance:

1. A bone page with deep Gulf teal ink and one small copper accent.
2. Outfit set very large with tight tracking, against Plus Jakarta Sans at reading size.
3. A tall photograph of glossy paint holding the last warm light, with three quiet detail frames
   below it: water, polishing, interior.

Deliberately absent: black backgrounds, red accents, carbon fibre, chrome UI effects, neon,
checkered flags, stock tool icons, gradient headlines, stat rows, card walls and label rows.

The hero kicker is the only small uppercase label on the page. The step count and sample badge are
sentence-case interface microcopy, not decoration. The quote section starts with its badge and
heading, with no eyebrow line above it.

## Palette

Light theme only for now. Roles are named so dark mode can be added later without touching
components. The hex values below are the shipped defaults; edit them in `data/site.js` and run the
build.

| Token | Hex | Role |
| --- | --- | --- |
| `--bone` | `#F1F2EC` | Page background. A limestone white with a green cast, not cream. |
| `--paper` | `#FBFBF7` | Raised surfaces, mobile menu, sticky bar. |
| `--ink` | `#15211F` | Headings and body text. Near-black with a green undertone. |
| `--ink-soft` | `#4F5D59` | Secondary text. 6.3:1 on bone. |
| `--ink-faint` | `#5C6763` | Small secondary text that now meets AA. |
| `--teal` | `#14575B` | Primary buttons, brand marks, links. 7.4:1 on bone. |
| `--teal-deep` | `#0B3639` | Footer, button hover, strong bands. |
| `--copper` | `#B4693F` | Small accents, focus rings, the sun. Never body text. |
| `--copper-light` | `#D89B72` | Copper on dark teal only. |
| `--line` | `#DADDD3` | Hairlines and borders. |
| `--line-strong` | `#C4C9BC` | Underlines that need to read as structure. |

The hero has one primary action, Get a quote, which scrolls to the estimate. Call and WhatsApp sit
beside it as secondaries. The header and sticky mobile bar keep direct contact one tap away. Teal
is the only action colour, so the page does not turn into a wall of buttons.

## Type

- **Display: Outfit** 500 and 600. Tight tracking (`-0.035em`) at large sizes, line-height 0.94.
- **Body and UI: Plus Jakarta Sans** 400, 500, 600. Base 17px, line-height 1.6.
- Scale: 13, 15, 17, 18, 20, 32, 46, 84, fluid with `clamp()`.
- Headings are sentence case. No all-caps label rows. The one hero kicker is small, letter-spaced
  and used once.
- Line length: 34 to 38 characters for the hero lede, 62 to 66 for body paragraphs.

## Photography

All photos are local WebP files in `public/assets/images`. Credits and source links live in `CREDITS.md`.
The set is chosen for Gulf light and for the work itself, not for a particular car brand.

| Slot | File | Crop | Role |
| --- | --- | --- | --- |
| Hero | `hero-coastal-sunset.webp` | 1600 by 2000, 4:5 | A whole clean car in low coastal sun. Brighter than a paint close-up and readable behind the caption. |
| Strip 1 | `warm-rain-hood.webp` | 1000 wide, 4:5 | Beading on a warm-lit vintage hood, the first proof of surface care. |
| Strip 2 | `polishing-panel.webp` | 1000 wide, 4:5 | A hand polisher on a taped panel, the work itself. |
| Strip 3 | `interior-tan-leather.webp` | 1000 wide | Clean tan leather, the interior half of the offer. |
| Compare before | `compare-before.webp` | 1600 by 1067, 3:2 | Dust and sun-faded paint on a vintage hood. Shown left of the divider. |
| Compare after | `compare-after.webp` | 1600 by 1068, 3:2 | Polished sage-grey paint on a classic hood and fender, same palette as the before frame. Shown right of the divider. |
| Story sun | `story-sun.webp` | 1400 by 934 | An old parked car in warm golden-hour light. Warm copper tint. |
| Story rain | `story-rain.webp` | 1400 by 883 | Rain on a car window. Cool deep-teal tint. |
| Story salt | `story-salt.webp` | 1280 by 914 | A car on a winding coastal road. Sea-green teal tint. |
| Service wash and interior | `interior-cleaning.webp` | 1400 by 788 | A hand vacuuming a tan leather interior, the interior half of the offer. Warm light, no plate, badge or face. |

The services page uses `interior-cleaning`, `polishing-panel`, `warm-rain-hood` and
`interior-tan-leather`, one per service. The gallery shows the rest of the set as nine sample
photos. A replaced file updates every page that uses it, and the credits stay in `CREDITS.md`.

Rules for every photo:

- No readable licence plates, brand badges as the subject, or identifiable faces.
- Warm or neutral light. No blue neon, no black studio voids.
- Hero is 1600px wide and eager-loaded with `fetchpriority="high"`.
- Everything below the fold is `loading="lazy"` with intrinsic `width` and `height`. The strip photos
  are 1000px wide; the before/after pair is 1600px wide so the wide frame stays sharp.
- Alt text says what is in the frame, not what the shop sells. Each photo carries `alt` and
  `altEs`; the language toggle swaps the attribute, and the gallery lightbox reads the same pair.
- The photos are atmosphere for a sample template, never presented as the shop's own work.

## Sun, Rain and Salt

The story sits directly after "How we work". Three scenes, one at a time: Sun, Rain, Salt. Each has
one photo, a 3 to 5 word headline, one plain sentence about what Tampa does to a car, and one
"What helps" line pointing at polish, a sealant or ceramic layer, or a regular rinse. No numbers,
no UV figures, no warranty claims.

The pin only runs on a real desktop: `(min-width: 1024px) and (min-height: 640px) and
(hover: hover) and (pointer: fine)`, with motion allowed. Width keeps tablets and phones in
desktop-site mode on the stacked layout; height keeps short landscape windows from squeezing the
stage; the pointer test catches touch screens that report a wide viewport. `public/js/animations.js` and
`public/css/components.css` use the same query text, so the scrub and the pinned styles cannot disagree.

When it runs, the stage is exactly one viewport minus the header and the section heading lives
inside it, on the same left line as the rest of the page. The photo takes 55 to 60 percent of the
stage width and the full stage height; the copy is vertically centred beside it; the Sun, Rain and
Salt buttons sit at the bottom of the stage. The track is 280vh, scrubbed by native scroll. Photos
crossfade with a slight scale, the copy clears before the next copy arrives, and the tint shifts
warm, cool, sea green. The button row is a real button group; it jumps to a scene and keeps
`aria-pressed` in step with the scrub. All three scenes stay in the DOM and are readable by a
screen reader.

Everything else, including 390px phones, tablets, phones in desktop-site mode, short landscape
windows and `prefers-reduced-motion`, gets the same three stacked scenes with quiet reveals, no
pin: a pinned scrub under a thumb, with the fixed action bar, felt heavy. Without JS the stacked
scenes show every photo and line with no pin and no animation.

The "What helps" line is the point of each scene, so it is body size, not microcopy: a sentence-case
label at 600 over the line itself at body size.

The tint is the only colour change: each scene has a wash mixed from palette tokens (copper for
sun, deep teal for rain, teal for salt). Photos are local WebP under 150 KB, credited in
`CREDITS.md`.

The Sun, Rain and Salt chips are only useful while the pin runs, so they are hidden outside the
pinned query (phones, tablets, desktop-site mode, reduced motion) and shown again by the same
query that pins the stage. The "See packages" text link and the Book button share one 44px row,
vertically centred; the underline hugs the words instead of the tap target, and the row wraps
cleanly at 390px in both languages.

## Before / after

One wide frame sits between "How we work" and the detail strip: 4:3 on phones, about 16:9 from
720px up. It uses the pinned `img-comparison-slider`, not a hand-built slider. The frame has a 1px
`--line-strong` hairline border. The divider is a 2px paper line, the handle is a 44px paper disc
with two teal chevrons, and the Before and After tags are sentence case in the top corners. No
gradients, no uppercase labels.

The handle is keyboard operable, carries `role="slider"` with `aria-valuemin`, `aria-valuemax`,
`aria-valuenow` and a percentage `aria-valuetext`, and takes the same copper focus ring as the rest
of the page. The component focuses itself on pointerdown, so a press sets `data-pointer-focus` and
suppresses the ring; the next key press or blur clears the flag and returns the ring for keyboard
use. Vertical swipes keep scrolling the page; only horizontal drags move the divider.

The frame nudges itself 6% and back once, the first time it scrolls into view. It does not loop and
does nothing under `prefers-reduced-motion`.

The two frames are a sample pair from two different cars, chosen for a similar era, colour and
framing. The "Sample photos, not a customer's car." note sits directly under the frame, above the
caption and the gallery link, and the caption says "the kind of gloss" rather than claiming the
right frame is the left car after work.

## Space and layout

- Spacing scale: 4, 8, 12, 16, 24, 32, 48, 64, 96, 128.
- Page gutter: `clamp(20px, 5vw, 56px)`. Content width 1200px.
- Section rhythm: `clamp(64px, 9vw, 128px)`.
- Everything is left aligned on a single optical line. No centred hero, no centred section text.
- Desktop hero: about a 51 by 49 split, copy left, tall photo right. The photo column is 4:5.
- Mobile order: photo first, then kicker, headline, lede and actions. Get a quote spans the full
  width; Call and WhatsApp share the next row. The studio line is desktop only; the footer carries
  the address and the note covers mobile service. The photo is 4:3 so the headline still enters the
  first screen.
- The photo strip is three columns on desktop, one wide frame plus two squares on small screens.
  It is a quiet band, not a gallery.

## Packages

Three cards: Essential, Signature, Ultimate. Signature carries a subtle teal border and a faint teal
wash so it reads as the recommended choice without shouting. On mobile Signature appears first via
`order: -1`; desktop keeps the natural left-to-right order.

A toggle above the cards — "Add ceramic coating" — is a real `<button role="switch">` with
`aria-checked`. When on, the display price, the one-sentence line under the card name, the Book link
and the WhatsApp message all update. A small "with ceramic" tag appears next to the price. The
explanation sentence is plain: "A hard, slick layer that helps paint hold up to Tampa sun, rain and
salt air." No jargon.

Every price is clearly sample and comes from `data/site.js`. Each card ends with "Book this"
(linking to `booking.html?package=...&coating=1`) and a quiet WhatsApp link with a prefilled
message that includes the package name, the price and the coating state.

Alpine.js owns the toggle state. Tailwind is only used for hover, press, transition and
`aria-checked` colour. GSAP adds a subtle 0.26s stagger fade on the price numbers when the toggle
flips. The structural layout (grid, padding, borders, radius) lives in `components.css` so nothing
collapses if the Tailwind CDN fails. The toggle is keyboard and screen-reader friendly. The
description line uses a content-driven height on mobile and a fixed three-line minimum only at the
desktop grid breakpoint, so mobile stacks tighter and desktop keeps equal-height cards.

## Reviews

One large review at a time, swipeable. Swiper (already loaded) drives it with prev/next arrows,
clickable pagination dots (24px hit area, small visual dot) and a live region that announces the
current review index. The "Sample review" badge hugs its text via `align-self: flex-start` inside the
slide flex column. Every review is labelled "Sample review". No invented rating totals or counts.

## Service area

Chips for Tampa, South Tampa, Hyde Park, Westchase, Brandon. A plain line about mobile service.

## Google Maps on public pages (home service area + contact)

- The OpenStreetMap iframe is replaced by a click-to-load Google Maps placeholder.
- The map loads **automatically only when the consent banner was accepted** (and never when Global
  Privacy Control or Do Not Track is set). Otherwise it loads after an explicit **Load map** button
  click.
- The embed `src` lives in `data/site.js` as `map.embedUrl` (Google Maps → Share → Embed a map →
  copy src). An empty value means an address-only card with no iframe.
- The placeholder card shows the address and a **Load map** button. One line of body text reads:
  *"Loading the map shares data with Google"*.
- The iframe is lazy-loaded, has a proper `title` attribute, and uses a responsive aspect-ratio
  container. The **"Open in Google Maps"** link
  (`https://www.google.com/maps/search/?api=1&query=<address>`) stays rendered under the iframe.
- **privacy.html** states that Google Maps shares data with Google and only loads after consent or
  an explicit click.
- The admin Analytics Leaflet/OpenStreetMap map is **unchanged** — this replacement applies only to
  the public-facing home and contact pages.

A quiet "Already booked? Track your car" strip sits just before the FAQ: a plain GET form that
submits to `tracking.html?code=`.

## FAQ

Five `<details>`/`<summary>` items. Real answers about service time, mobile service, ceramic
lifespan in plain terms, how to prepare the car, and payment. Clicking one closes any others.
Keyboard operable, focus ring visible, chevron rotates on open.

The icon is a 24px box with two 12px bars forming a plus that becomes a minus on open. Native
marker hidden via `list-style: none` and `::-webkit-details-marker { display: none }`. Summary
has 56px min-height tap target. Smooth open/close via `interpolate-size: allow-keywords` and
keyframe height/opacity animation where supported; instant under `prefers-reduced-motion`.

## Services page

For people who are not car people. A short page hero, then four service rows. Each row has one
photo, the service name, one sentence about who it is for, a short "What's included" list in plain
language, a `From $X` sample price and a Book this button to `booking.html?service=<id>`. The price
is the sedan minimum from the same `quote.services` entry, so the quick quote and the page cannot
drift apart. Photo left, copy right on desktop; photo on top on a phone. The page closes with
"Not sure what you need?" linking to the quick quote on the home page.

## Gallery page

The before/after frame sits once at the top, then a masonry grid of the nine sample photos in 1, 2
or 3 aligned columns. Each item opens in GLightbox 3.3.1: keyboard arrows, Escape, swipe on touch,
captions in the current language and a 48px close control. Captions are bilingual and are rebuilt
when the language changes. Every image and lightbox slide is lazy. The page carries one sample
note: the quiet line under the before/after frame. The intro has none.

## Contact page

Contact cards for address, hours, tap-to-call, WhatsApp and email, the service-area chips and the
same lazy OpenStreetMap embed as the home page, with its single attribution and "Open in Google
Maps" link. Hours are a two-column grid: the day column keeps an 84px minimum with a 12px gap, so
the times line up in EN and ES. The rule is more specific than `.contact-card p`, which otherwise
breaks the rows apart.

The message form has real labels, name and message validation, errors under the fields and an
honest status line. It does not send anything: a valid submit opens WhatsApp with the
message filled in, and a mailto link offers the same message by email. No success message is shown
for a send that never happened. The form section carries enough bottom padding that the fixed
mobile bar never sits on the submit button.

## Contact form actions

- The primary **Send message** button is full-width on phones, spanning the full width of the form.
- The two quiet secondary links (WhatsApp prefill and mailto) each sit on their own row underneath
  the input area, so they are never overlapped by the docked preview circle or other elements.
- The docked 48px teal preview circle (bottom-right) never covers the form buttons or the quiet
  links — it maintains clear space below the fixed mobile bar and above the footer.

## Booking page

A real request form, not a placeholder. The nav marks it current.

Service and vehicle selects, then two radio-card groups: mobile service or studio drop-off, and a
time window (morning, midday, afternoon). A native date input offers the next 14 days, computed in
`America/New_York`, and rejects days the studio is closed, read from `hours[]`. Name and phone are
required; email and notes are optional. A hidden honeypot field catches bots. A package link or the
quick quote fills `vehicle`, `service`, `package` and `coating=1` in the URL, prefills the form and
shows the carried values as plain chips.

Validation runs inline with EN and ES errors under each field. A successful submit swaps to a result
panel showing the tracking code large (format `GS-XXXX-XXXX` from `data/site.js tracking.prefix`),
a Copy button, a "Track this car" link to the tracking page, and a prefilled Confirm on WhatsApp
button that includes the code in the message. A failed submit shows the error panel with Call and
WhatsApp fallbacks. The submit button carries a loading state while the request is in flight. The
fixed mobile bar never covers the submit.

## Tracking page

`public/tracking.html` (generated from `src/tracking.html`), `noindex`. The nav marks it current.

One input plus a button. Reads `?code=` from the URL on load. Shows the current status in plain
words, a vertical stepper (done / current / upcoming), the customer-visible timeline with times and
notes, and the estimated ready date. Cancelled shows a calm panel instead of the stepper. Call and
WhatsApp buttons carry a message that includes the code. Loading state, helpful inline errors, an
`aria-live` region for status changes, `prefers-reduced-motion` respected. EN and ES from
`data/site.js`.

Customer status labels (from `data/site.js`): `new` = Request received, `confirmed` = Confirmed,
`checked_in` = Car arrived, `in_progress` = In progress, `quality_check` = Final check,
`ready` = Ready for pickup, `completed` = Completed, `cancelled` = Cancelled.

In demo mode (Supabase env vars missing) the page offers the four sample codes from
`/api/config` as chips with a Demo note.

FastAPI at `api/index.py`, deployed as a single Vercel Python function (Vercel entrypoint
`api/index.py`; `requirements.txt` at the project root; `.python-version` pins 3.12).

Endpoints:
- `POST /api/bookings` — create a booking request, returns `{ ok: true, tracking_code: "GS-XXXX-XXXX" }` (or `demo: true` in demo mode).
- `GET /api/track/{code}` — public status lookup, no personal data returned.
- `GET /api/config` — demo flag and sample tracking codes for the tracking page.

Tracking codes use the prefix from `data/site.js tracking.prefix` (default `GS`) followed by 8
characters from an alphabet that excludes `0`, `O`, `1`, `I`, `L`. Input is forgiving: lowercase,
spaces and missing dashes are accepted. Collisions retry until unique.

With `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` set, the function writes to Supabase using the
service role key. `supabase/schema.sql` creates `bookings` (with `tracking_code` unique and
`estimated_ready`), `booking_events`, `admins` and `rate_limits`; RLS is enabled on all four tables
with no public policies, so only the server (service role) can write. Rate limits live in the
database because serverless memory is not shared (read-modify-write can race; best effort).

Demo mode is automatic when the Supabase pair is missing: nothing is written, `POST /api/bookings`
returns a sample code with `demo: true`, and the tracking page offers the four sample codes as chips
with a Demo note.

The order detail timeline (admin) is a vertical daisyUI timeline: each event has a dot, the
localized status label, a readable date/time and a note underneath. System notes are never displayed:
legacy "Moved to <key>" notes and notes equal to the status label (or known STATUS_NOTES) are hidden,
new booking_events rows no longer store them, and raw status keys are never shown (localized fallback).
The public tracking timeline received the same note filter and wrapping fixes.

The order dialog has a sticky header, a scrollable body with safe-area bottom padding, and
tables/fields that wrap at 390px.

`vercel.json` exists for security headers only (`X-Content-Type-Options: nosniff`,
`Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: SAMEORIGIN`); no CSP because
the site depends on the Tailwind Play CDN, Alpine, GSAP, GLightbox and the OpenStreetMap iframe.

## Preview dashboard and demo popups

The admin has a client-only preview mode for people who want to see the dashboard
without a server account. It is not a demo login: no demo credentials exist on the
API, and the real admin login and live data path are unchanged.

A mode flag in `sessionStorage` puts the admin in preview, so a new visit still
lands on the login page, while the preview data lives in `localStorage` under
`gs_preview_v1`. A first entry seeds 14 sample orders across every status, with
random names, vehicles, services, dates around today, `GS-DEMO-` codes and timeline
events. The store is versioned and split into sections (`orders`, then `analytics`,
`facebook`, `settings`) so later screens can add data without a rewrite.

Every admin data call goes through one adapter (`public/js/admin-data.js`) with two
implementations: LIVE calls `/api/admin/*`, PREVIEW reads and writes the local store.
The templates and Alpine code are shared. Preview never calls an admin endpoint and
never renders live data, even if a real admin cookie exists. Status moves, customer
notes, internal notes and estimated dates behave like the server: a status change
adds a timeline event, the other edits update the row.

The preview is unmistakable: a top banner on every admin page, a PREVIEW badge in
the header (daisyUI `badge-secondary`, distinct from the green LIVE badge), a
welcome dialog once per session, and a portfolio link in the sidebar. Reset sample
data reseeds the store; Sign in leaves preview. Password change says it is not
available. Sign out in preview exits preview.

The public site carries a docked 48px teal circle on the bottom-right edge from the first
second: above the sticky mobile bar when above lg, with footer clearance padding so it
never covers text or buttons; below lg it no longer sits over the mobile bar. After 60
seconds of accumulated visible time (sessionStorage, counted across pages,
hidden-tab time excluded) it expands once per session into a non-modal dialog with
the heading "Curious how a shop manages bookings?", an "Open admin preview" primary
button and a quiet "Not now". Not now, the X and Escape only shrink it back into the
circle; the circle stays for the session and reopens the card on tap. The card is
full width minus 16px margins on phones, sits above the sticky bar, and never steals
focus on auto-open; opening by tap moves focus into the card. It is hidden on admin
pages, while another dialog is open, and for the rest of the session after the
visitor enters the admin preview. Reduced motion removes the transition.

The footer shows "Admin login" under "Track your car" when `adminLink` is `demo` or
`staff`; with `demo`, the mobile menu keeps the "Admin preview" link.

Tracking codes that start with `GS-DEMO-` resolve from the same preview store, so a
status changed in the preview dashboard shows on the tracking page in that browser.
Real codes always go to the API and never read local storage.

## Admin pages

`/admin/*.html` is staff-only and shares the brand but not the marketing layout. It is built from
daisyUI 4.12.24 (pinned from jsDelivr, the Tailwind 3 line) plus Tailwind utilities: a drawer
sidebar (fixed from 1024px), navbar, menu, stats, tabs, cards, badges, a modal order detail, a
vertical steps timeline, toast, alert, inputs, selects and textareas. Lucide icons and Alpine keep
the existing behaviour: login, the Orders board, search, status moves, notes, password change,
EN/ES, the PREVIEW, LIVE or DEMO badge and the 30-second refresh.

### Admin visual polish

- **Responsive admin shell:** Below 768px a slide-out drawer with the hamburger; 768–1023px a
  persistent ~72px icon-only rail with tooltips, active marker and icon-only language/sign-out; 1024px+
  a ~256px full sidebar with icon+label, LIVE/PREVIEW badge, user email, language toggle and sign out.
  A desktop collapse/expand toggle is remembered in `localStorage` under `gs_admin_nav_collapsed`
  (default expanded). The sidebar is sticky/fixed and the content scrolls on its own, with no
  horizontal page scroll.
- **daisyUI drawer caveat:** the prebuilt daisyUI styled.css used here has no `.drawer-open` rule
  (it is a Tailwind-plugin feature), so the persistent layout is implemented with Tailwind
  utilities (`md:!flex`, `md:!sticky`, `transform-none`, order and width utilities). Note this so a
  future compiled-daisy build does not double-apply.
- **Alerts and notices (all admin pages, JS notices and toasts):** always horizontal flex rows —
  icon left, aligned to the first text line, left-aligned text, action wrapping under on narrow
  screens; calm 10% tinted backgrounds with a thin same-hue border and dark readable text (teal
  info, copper warning, muted red error, green success), never solid dark fills.
- **Small-screen fixes:** the Facebook payload modal footer stacks reversed with a full-width button
  on phones; toasts use tinted rows with a viewport max width.
- **Preview banner:** a slim single-row bar (PREVIEW badge, one short sentence, small Reset/Sign-in
  actions or an overflow menu on phones), with the full explanation behind an info toggle.
- **Order-dialog timeline rows are horizontal:** a fixed dot column, a gap, then the status label,
  date/time and note.

The admin stack is isolated. Its pages load the Tailwind Play CDN with an admin-only inline config
(preflight on, the brand hairline as the default border colour, and the daisyUI colour names mapped
to CSS variables), daisyUI, the brand tokens and the admin script. They do not load the public
`base.css`, `components.css` or `animations.css`.

`public/css/admin.css` holds the `[data-theme="gulf"]` block that maps the brand palette to daisyUI
theme variables, plus the one `[x-cloak]` rule Alpine needs. Everything else is a daisyUI component
or a Tailwind utility. Status chips stay calm: neutral for early and late states, teal for active
work, copper for ready, and a muted red only for cancelled; a small copper dot marks a new card.

## Active state everywhere

- **Links**: `aria-current="page"` when the link represents the current page. Styling is driven by
  Tailwind `aria-current` variants so assistive tech and visual appearance always agree.
- **Tabs** (nav pills, in-page tab groups): `role="tab"` + `aria-selected`. The selected tab gets a
  filled background, semibold text and an underline with at least 4.5:1 contrast against the page
  background. The unselected tabs remain neutral.
- **Filters / toggles**: `aria-pressed` toggles state. Styling is driven by Tailwind `aria-pressed`
  variants — the pressed/on state receives the same teal tint, text and icon treatment as other
  active states.
- **Admin drawer / rail / sidebar**: The admin has an exact pathname route map. The known items are
  `messages`, `orders`, `analytics`, `facebook`, `gtm`, `settings`. Unknown paths = none — never a
  default. Exactly one item is current at all times, set in the drawer, rail and full sidebar based on
  the current route. Active style: 10% teal tint on background, teal text and icon, semibold font, and
  a 3px teal inset bar on the left edge. The phone drawer scrolls the active item into view.
- **In-page tab groups** (Facebook tabs, Analytics range switcher, message filters, EN/ES language
  toggle): one selected tab is indicated with a filled background, semibold text and an underline.
  Contrast ratio meets at least 4.5:1.
- **Public header** (desktop): the current-page link gets a teal underline.
- **Public header** (mobile menu): the current page gets a left teal bar and bold text.
- **Footer**: stays neutral — no active styling.

## Google Maps on public pages (home service area + contact)

- The OpenStreetMap iframe is replaced by a click-to-load Google Maps placeholder.
- The map loads **automatically only when the consent banner was accepted** (and never when Global
  Privacy Control or Do Not Track is set). Otherwise it loads after an explicit **Load map** button
  click.
- The embed `src` lives in `data/site.js` as `map.embedUrl` (Google Maps → Share → Embed a map →
  copy src). An empty value means an address-only card with no iframe.
- The placeholder card shows the address and a **Load map** button. One line of body text reads:
  *"Loading the map shares data with Google"*.
- The iframe is lazy-loaded, has a proper `title` attribute, and uses a responsive aspect-ratio
  container. The **"Open in Google Maps"** link
  (`https://www.google.com/maps/search/?api=1&query=<address>`) stays rendered under the iframe.
- **privacy.html** states that Google Maps shares data with Google and only loads after consent or
  an explicit click.
- The admin Analytics Leaflet/OpenStreetMap map is **unchanged** — this replacement applies only to
  the public-facing home and contact pages.

The Orders board is columns of cards from 1024px and a card list with a scrolling status tab row
below that. The header badge reads `/api/health`, and the login card says plainly when admin is not
configured.

## Analytics and consent

A small, first-party analytics layer measures how the site is used without third-party trackers.
Nothing is collected before a choice: no cookie, no request, no IDs. The consent banner appears on
public pages in EN and ES with equal-weight Accept and Decline, no dark patterns, and the choice is
stored in `localStorage` as `gs_consent` (`granted` or `denied`). "Privacy choices" in the footer
and on `privacy.html` reopens the banner. Global Privacy Control or Do Not Track counts as a
decline: if no stored choice exists the banner is not shown and `denied` is saved; when opened via
Privacy choices a GPC note shows and Accept is hidden.

After Accept the site keeps a first-party visitor UUID in `gs_analytics_vid` and a session UUID in
`gs_analytics_session` with a 30-minute inactivity timeout. There are no analytics cookies and no
fingerprinting. The full IP is never stored: only a masked IP for display, plus daily-salted
SHA-256 hashes of the IP and of the user agent for unique counting. The salt is
`SHA-256("ANALYTICS_SALT:YYYY-MM-DD")`, rotated daily (yesterday's salt is derivable); if
`ANALYTICS_SALT` is unset no hashes are stored. Raw IP and UA are never logged. Raw events are kept
190 days and deleted by a daily Vercel Cron (`0 4 * * *`) hitting `GET /api/cron/analytics-purge`,
protected by `CRON_SECRET` (503 when unset, 403 for a wrong or missing bearer, 204 in demo).

- **Beacon.** `POST /api/t` accepts a small JSON payload, same-origin with an Origin check, an
  in-memory rate limit (120/min/IP, best effort per instance) and always returns 204 for accepted
  or dropped events. Demo or no-Supabase accepts and drops. Bots, admin visits (`/admin` or a valid
  admin cookie) and prefetches are ignored.
- **Events.** `pageview`, `click_call`, `click_whatsapp`, `quote_start`, `quote_result`,
  `booking_open`, `booking_submit`, `track_lookup`. Click events send only a fixed target
  descriptor, never phone numbers or URLs. Enrichment uses Vercel geo headers (country, region,
  city, lat/lng, timezone; city is RFC3986-decoded), `user-agents` parsing, language, referrer
  host, UTM and path.
- **Storage.** `analytics_events` holds `id`, `ts`, `visitor_id`, `session_id`, `event`, `path`,
  referrer/UTM fields, geo, device/browser/OS, `lang`, `ip_masked`, `ip_hash`, `ua_hash`,
  `consent` and `extra` jsonb, with indexes on `ts`, `visitor_id` and `event`. RLS is enabled with
  no policies (service role only). `bookings.visitor_id` (nullable) links a booking to its analytics
  visitor and drives the funnel. Roughly 460-520 bytes per event row including indexes (~45-55 MB
  per 100k events).

**Privacy.** fbp/fbc are stored on a booking only when marketing consent is true. The consent banner
and `privacy.html` now state that Accept also allows Google Tag Manager / Google Analytics and Meta
measurement / advertising, and that Decline loads none of them. A new `gtm_server_forward` setting
(default OFF) forwards analytics events server-side and must only be ON when the GTM container itself
does not also send the same events to GA4 (double counting). GA4 Measurement Protocol payload notes for
the docs: `session_id` and `engagement_time_msec` are needed for standard reports; `user_location`
(country_id, city, region_id when ISO) plus device (category, language, OS, browser, browser version)
and `timestamp_micros` carry location/device/time so GA4 does not attribute visits to the server; we
deliberately do NOT forward the full IP or raw user agent.

Shop timezone: `shop.timezone` in `data/site.js` (default `America/New_York`) now drives analytics
day buckets, "New today", date ranges and CSV day grouping, with DST-correct bounds.

The admin dashboard at `/admin/analytics.html` reads through admin-auth, no-store, noindex GET
endpoints under `/api/admin/analytics/` (`summary`, `timeseries`, `geo`, `sources`, `pages`,
`devices`, `funnel`, `heatmap`, `visitors` and `visitors/{uuid}` drill-down). Ranges are 7d, 30d,
6m or a custom start/end (ISO dates, end >= start, not future, span <= 190 days), computed as UTC
inclusive days with a previous equal-length period for change percentages. The page shows a range
switcher, five stat tiles with change arrows, a Chart.js 4.6.2 line chart, a funnel with drop-off,
ranked locations plus a Leaflet 1.9.4 / OpenStreetMap map, top pages, sources/UTM, a devices
doughnut, browser/OS tables, a 7x24 heatmap, and a visitors table with masked IP, location,
device, source, a booked badge, a timeline modal, pagination and CSV export, with skeleton, empty
and error states in EN/ES and mobile-first tables-as-cards. Chart.js and Leaflet are CDN-pinned on
this page only.

Preview mode reads about six months of deterministic synthetic events (2837 events, mulberry32
fixed seed) from the local preview store through the same adapter and shows a sample-data note.
Nothing is sent to a server in preview.

## Facebook, Pixel and conversions

The Facebook Pixel and Conversions API are integrated with consent gating and server-side event forwarding. The Pixel loads only after the user grants consent (`localStorage gs_consent = granted`) and never when Global Privacy Control or Do Not Track signals decline; a missing Pixel ID means nothing loads. The Pixel ID is obtained from the public `GET /api/facebook/config` endpoint, which returns only the pixel ID. Events sent include PageView on all pages, ViewContent on services/packages and quote results (using `content_name`), Contact on call/WhatsApp clicks, and Lead on booking submission. Each event carries a UUID `event_id` that is shared with the booking POST so the server can dedupe with the browser event (Meta dedupes identical `event_name + event_id`). The `_fbp` cookie and `fbclid` are stored, built into `fbc` as `fb.1.<ts>.<fbclid>`. Withdrawing consent revokes the pixel (`fbq` consent revoke, script and cookies removed).

Server-side, the Conversions API uses Graph API v27.0, POSTing to `https://graph.facebook.com/v27.0/{PIXEL_ID}/events`. The access token lives ONLY in the `META_CAPI_TOKEN` Vercel env var—never in the database or UI (the UI shows set/not set). A `settings` table (key/value, admin only, RLS no policies) stores `fb_pixel_id`, `fb_mode` (off/manual/auto), and `fb_test_event_code`. Bookings carry `marketing_consent`, `consent_at`, `fb_event_id`, `fbp`, `fbc`, `client_ip`, `client_user_agent` (stored ONLY when `marketing_consent` is true), and `fb_status` (not_sent/sent/failed/skipped) with `fb_sent_at`. Normalization then SHA-256 hashing lowercases and trims email, extracts digits with country code for phone (US 10-digit gets `1` prepended), lowercases first/last name with no punctuation, lowercases city with no spaces/punctuation, uses 2-letter state, first 5 digits of ZIP, and 2-letter country. Hashed fields are `em`, `ph`, `fn`, `ln`, `ct`, `st`, `zp`, `country`, `external_id`; not hashed are `client_ip_address`, `client_user_agent`, `fbp`, `fbc`, plus `action_source`, `event_source_url`, `event_time` (unix), and `event_id`. Meta accepts events up to 7 days old; older bookings show "too old to send" instead of a failing button. The `facebook_events` log stores the HASHED payload and the response (`events_received`, `fbtrace_id`); never raw personal data. Auto mode sends the Lead right after saving a consented booking; a Meta failure never fails the booking (`fb_status failed`, admin can retry).

## Google Tag Manager

A consent-gated GTM container (public/js/gtm.js) loads only after the user grants consent (`localStorage gs_consent = granted`) and never when Global Privacy Control or Do Not Track signals decline; the container ID comes from the public `GET /api/gtm/config` endpoint. The container pushes dataLayer events mirroring the analytics events: `consent_update`, `pageview`, `click_call`, `click_whatsapp`, `booking_open`, `quote_start`, `quote_result`, `booking_submit` (with `event_id`), and `track_lookup` (with `has_code` flag). Revoking consent removes the GTM script, clears dataLayer and deletes `_ga`/`_ga_*` cookies. No PII is stored in the dataLayer.

Server-side, every accepted analytics event from `POST /api/t` is also forwarded to GA4 via the Measurement Protocol: `pageview` maps to `page_view`; other event names are unchanged. The `client_id` is set to the `visitor_id`. Up to 10 scalar extra keys may be attached, and `page_location`, `page_referrer`, `language`, `engagement_time_msec` and UTM parameters are also sent. Forwarding posts to `<gtm_server_url>/g/collect` when a server container is configured, otherwise to `https://www.google-analytics.com/mp/collect`. Forwarding is consent-gated, awaited with a 2.5s timeout, and can never change the beacon's 204 or fail a booking. This survives adblockers because the send is server-side.

The GA4 API secret never lives in the database or the UI: it exists only as the Vercel env var `GTM_API_SECRET` (the UI shows set/not set).

## Quick quote

The estimate sits directly under the hero so the primary action lands on it. Desktop is a calm
two-column split: a short promise on the left, a paper card on the right. Mobile stacks the intro
and card. The intro opens with the sample badge, not an eyebrow label.

- One question per step: vehicle, service, estimate. Big cards, not a form.
- Options are real buttons with `aria-pressed`; the selected card gets a teal border, a faint teal
  wash and a filled check. Everything is at least 64px tall on mobile and 112px on desktop.
- The card box itself is CSS-owned: flex, gap, padding, min-height, border, radius and the title,
  note and check positions live in `components.css`. Tailwind is only responsible for hover, press,
  `aria-pressed` colour and the transition, so a blocked or slow Play CDN cannot collapse the layout.
- The card header carries Back and "Step n of 3"; three segments show progress. Back is hidden on
  step 1 and appears on later steps, so the count stays in the same place.
- The result repeats the two choices, then the range in the display face, the confirmation line,
  one included sentence and two actions. Book this is primary; WhatsApp is secondary.
- Booking carries `?vehicle=` and `?service=`. The WhatsApp link is prefilled with the choices and
  range in the visitor's language.
- After a taller step appears on mobile, the card scrolls just enough to keep both result buttons
  above the fixed bar.
- No email, phone or name fields. Sample prices are labelled in the intro and confirmed again under
  the range.

## Radius and depth

- `--r-sm` 8px, `--r-md` 12px, `--r-lg` 20px. Buttons 10px. No pill buttons on desktop.
- Depth is almost flat. One soft long shadow under the hero photo; one hairline at a time.
- The header is solid bone so moving content never bleeds through it. The sticky mobile bar uses a
  light blur because it sits over scrolling content.

## Libraries

Pinned from CDNs, no bundler and no local `node_modules` at runtime.

| Library | Version | Role |
| --- | --- | --- |
| Tailwind Play CDN | 3.4.17 | Utilities, hover, press and state classes. |
| Alpine.js | 3.17.6 | Menu, language toggle, scroll state and the three-step quote. |
| Lucide | 1.88.0 | Line icons for phone, WhatsApp, calendar, back and checks. |
| GSAP + ScrollTrigger | 3.12.5 | Hero fade-up, photo parallax, scroll reveals, quote step change, price count-up and the Sun, Rain and Salt scrub. |
| Swiper | 14.5.0 | The home page review carousel. |
| img-comparison-slider | 8.0.7 | The before/after frame on the home and gallery pages. Divider colour and width come from its CSS custom properties; the handle and tags are light DOM. |
| GLightbox | 3.3.1 | The gallery lightbox: keyboard, touch swipe, captions, close button. |

Tailwind reads `public/js/tailwind.config.js`, which is generated from `data/site.js` by `build.mjs`.
Preflight is disabled because `css/base.css` already owns the reset. `base.css` declares the
`--tw-*` defaults and the `border-style: solid; border-width: 0` pair that transform and border
utilities need without preflight, so hover scale and press translate still work. Do not remove
either block. The Play CDN warning in the console is expected for this static template; a
production build can swap it for a compiled stylesheet without changing any markup.

Tailwind is not trusted with structure. The quick-quote card layout is written in
`components.css`, and the markup only carries utilities for hover, press, `aria-pressed` and
transition. If the CDN is blocked, the estimate still lays out correctly; only the selected-state
colour and motion fall away.

## Buttons and links

- Primary: solid teal, bone text, 44px tall, 10px radius. Hover darkens to deep teal, press moves
  down 1px. Get a quote uses it in the hero; Book this uses it in the estimate.
- Secondary: transparent with a `--line-strong` border. Hover moves the border and label to teal.
- Quote options: paper cards with a hairline. The box is built in `components.css`; selected state
  comes from the `aria-pressed:` Tailwind variants, so the same attribute drives styling and
  assistive technology. Press moves 1px.
- Text links: underline from the line colour, copper on hover.
- Nav links: 1.5px copper underline that grows from the left on hover. Current page keeps it.
- All colour, border and press changes are Tailwind utilities on the element. The custom CSS keeps
  the drawer transition, the menu icon morph, the nav underline and the focus ring, which utilities
  cannot express as cleanly.
- Focus: 2px copper outline, 3px offset, visible on bone, paper and teal.

## Motion

Quiet and physical, like light moving across a panel.

- One page-load timeline: hero kicker, three masked headline lines, lede, actions and studio line
  rise in order. The photo fades in at the same time.
- Scroll motion is limited to the hero photo parallax, quiet reveals for the note, before/after
  frame and photo strip, one 6% nudge of the before/after handle, and the Sun, Rain and Salt scrub.
- Quote steps fade up 16px over 0.42s. The result range counts from zero over 0.8s and settles on
  the exact sample minimum and maximum. Back and language changes do not replay the count.
- No perpetual loops and no motion on every section. No wheel hijacking and no scroll snapping.
  Exactly one pinned scrub is allowed per page: the Sun, Rain and Salt story. It uses native
  scroll for its full 280vh, never captures the wheel, never changes scroll speed and never
  snaps. It only runs above 1024 by 640 with a fine pointer and no reduced-motion preference; it
  disappears under `prefers-reduced-motion` and without JS.
- Everything is disabled under `prefers-reduced-motion`: the step appears without motion and the
  range is written immediately. Content is visible without GSAP.

## Do

- Keep one idea per screen and let space do the work.
- Use real Tampa references: sun, rain, salt air, Hillsborough County, the bay.
- Write numbers as ranges in plain dollars. No fake precision.
- Test at 390px first, in bright light, one thumb. Walk the full quote and check both result
  buttons clear the sticky bar.

## Don't

- No dark theme, dark sections or inverted cards.
- No red, orange gradients, chrome, gloss or checker plate.
- No label rows, numbered steps outside real sequences, or 01 and 02 decoration.
- No emoji icons. No star ratings or review counts until real ones exist.
- No headline ending in a full stop.
- No em dashes in marketing prose.
- No invented proof of any kind.
- No stock car presented as the shop's own detail work.

## Rebranding checklist

Edit `data/site.js` for the shop name, tagline, kicker, phone, WhatsApp number, email, address,
hours, service areas, packages, prices, reviews, social links, colours, fonts, photos and SEO copy.
Replace `assets/favicon.svg`, the photos in `public/assets/images` and the credits in `CREDITS.md`. Then
run `npm run build` and commit the generated HTML, `public/css/brand.css` and `public/js/tailwind.config.js`. The
full checklist lives in `REBRAND.md`.

## Dark mode slot

`tokens.css` keeps semantic roles (`--bg`, `--surface`, `--text`, `--line`) mapped to the light
palette in `:root`. A future `[data-theme="dark"]` block remaps only those roles. Components
already consume roles, so no component changes should be needed.

## /api/health

Reports booleans for the `analytics_events`, `facebook_events` and `settings` tables and for
`ANALYTICS_SALT`, `CRON_SECRET`, `META_CAPI_TOKEN` and `GTM_API_SECRET` (set or not set, never
values).
