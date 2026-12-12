# Rebrand this template

One file holds the shop facts. Edit it, run the build, replace the favicon and any photos.

## 1. Edit `data/site.js`

| Area | Keys | Notes |
| --- | --- | --- |
| Shop | `shop.name`, `shop.tagline`, `shop.taglineEs`, `shop.description`, `shop.descriptionEs`, `shop.city`, `shop.studioLine`, `shop.studioLineEs`, `shop.headline`, `shop.kicker`, `shop.kickerEs` | Headline is an array, one line per entry. City is used in the hero caption. |
| Note | `note.heading`, `note.body1`, `note.body2`, `note.link` | The short "How we work" block under the hero. Each key holds an `en` and an `es` string. |
| Quick quote | `quote.*`, `quote.vehicles[]`, `quote.services[]` | Intro and step labels, vehicle names and notes, service names, includes copy, WhatsApp message and the note under the price. Prices live in `service.prices.sedan/suv/truck` as `min` and `max`. Keep those three vehicle ids and change only their labels; the template maps price columns by id. Replace every sample range. |
| Photos | `photos.hero`, `photos.strip[]`, `photos.compare`, `story.scenes[].photo`, `quote.services[].photo` | Local file path, intrinsic width and height, `alt` and `altEs`, and the source credit (Unsplash or Wikimedia Commons). The compare captions, labels, sample note and gallery link are here too. See section 3. |
| Story | `story.heading`, `story.lede`, `story.scenes[]`, `story.seePackages`, `story.book` | The Sun, Rain and Salt block after "How we work". Each scene carries a label, 3 to 5 word headline, one plain Tampa sentence, a "What helps" line and its photo, in EN and ES. Keep the three scene ids `sun`, `rain` and `salt`; the tint classes are keyed to them. |
| SEO | `seo.title`, `seo.description`, `pages.<page>.seo` | The global pair covers the home page. Each inner page has its own title, description and Open Graph tags under `pages`. |
| Pages | `pages.services`, `pages.gallery`, `pages.contact`, `pages.booking` | Headings, ledes, form labels, validation and status text, per-page SEO. Every string carries `en` and `es`. `pages.index` only holds page flags (reviews, compare). |
| Service page | `quote.services[].who`, `.pageIncludes[]`, `.photo` | One plain "who it is for" sentence, a short included list and one photo per service. Prices come from the same service's `prices.sedan.min`, so there is one price source. |
| Phone | `contact.phoneDisplay`, `contact.phoneHref` | Display is what people read. Href is digits with country code, no spaces. |
| WhatsApp | `contact.whatsappDigits` | Country code plus number, digits only. No plus sign. |
| Email | `contact.email` | Use the shop's real address. |
| Address | `address.line1`, `address.line2`, `address.note` | Set `note` to an empty string once the address is real. |
| Hours | `hours[]` | Each row needs English and Spanish day and time strings, plus a `weekdays[]` array. `weekdays[]` and `closed: true` drive both the booking date rules and the tracking estimated-ready date logic, so they must match the real schedule. |
| Service area | `serviceAreas[]` | Used by the service-area section and mobile-service copy. |
| Packages | `packages[]` | Name, price, note, summary and includes. Replace every sample price. |
| Reviews | `reviews[]` | Replace the sample reviews with real ones, with permission. Remove the placeholder flag only then. |
| Social | `social[]` | Label and URL. The footer currently leaves these for the next phase; they are ready for the contact page. |
| Brand colour | `brand.colors` | Bone, paper, ink, teal, copper, lines and footer colours. Keep the same contrast relationships. |
| Fonts | `brand.fonts` | Family, weights and fallback stack for display and body. The Google Fonts URL is generated. |
| Interface labels | `ui` | Nav, call, book, menu, footer headings and the skip link, in English and Spanish. |
| Admin link | `adminLink` | `"off"` hides it, `"staff"` shows Admin login under Track your car in the footer, `"demo"` also shows Admin preview in the mobile menu. This deployment is `"demo"`; set it to `"off"` for a real shop. Every admin page stays noindex and is disallowed in `robots.txt` whatever the value. |
| Preview | `preview.enabled`, `preview.portfolioUrl`, `preview.idleMs` | The client-side admin preview. Set `enabled` to false for a real shop: no preview button, banner, welcome dialog, public card or portfolio link renders. `portfolioUrl` points at the designer's portfolio; `idleMs` is the visible-time delay before the public card (60000). |
| Legal | `legal.disclaimer` | Keep the sample-content note until every placeholder is gone. |
| Privacy and analytics | `pages.privacy.*`, `consent.banner.*`, `ui.footer.privacy*` | Consent banner and `privacy.html` copy (EN/ES) live in `data/site.js`. They are sample text to review with a lawyer before launch; keep the consent choices honest and equal-weight. |

The default content is deliberately fake:

- Phone `(813) 555-0147` uses the reserved 555 exchange.
- Email `hello@gulf.example` uses the reserved `.example` domain.
- Address `1200 Sample Street` is invented.
- Package prices say `Sample price`; quote ranges carry a `Sample prices` badge and a confirmation
  line under the range.
- Reviews are labelled `Sample review`.

Do not present any of these as real customer proof.

## 2. Run the build

Requires Node 18 or newer. No packages.

```bash
npm run build
```

This writes:

- public/ HTML files from `src/*.html`
- `public/css/brand.css` from the colour and font keys
- `public/js/tailwind.config.js` from the same colour, font, radius and spacing keys

All three are committed so the site still works on any static host without Node. Do not edit the
generated files by hand; edit `src/index.html` or `data/site.js`, then rebuild.

## 3. Replace the mark and images

- `public/assets/favicon.svg`: the copper sun over a teal horizon. Replace it with the shop mark.
- `src/partials/brand-mark.svg`: the header and footer mark.
- `public/assets/images/`: ten local WebP photos used by the hero, the before/after frame, the photo
  strip, the Sun, Rain and Salt story and the services page. `interior-cleaning.webp` is from
  Wikimedia Commons under CC BY-SA 4.0, credit Juanacosta84; keep that attribution when rebranding.
  The rest are Unsplash. Keep the file names or update `photos`, `story.scenes[].photo` and
  `quote.services[].photo` in `data/site.js` at the same time.
- `CREDITS.md`: photographer name and source link for every photo, Unsplash or Wikimedia Commons.
  Add a row when you add a file.

**Replace the before/after pair with the shop's real work.** The shipped pair is two different
Unsplash cars and is labelled "Sample photos, not a customer's car." Once the shop has a real
before/after pair of the same panel, in the same light and from the same angle:

1. Crop both frames to the same 3:2 ratio, export WebP around 1600px wide, and save them as
   `compare-before.webp` and `compare-after.webp` (or update the paths).
2. Update `photos.compare.before` and `.after` in `data/site.js` with the real width, height, alt
   text and credit.
3. Remove the sample note from `photos.compare.sample` or replace it with the shop's own wording.
   Update the caption so it describes that car, not a general example.
4. Update `CREDITS.md`, run `npm run build`, and check the divider at 25%, 50% and 75% on a phone
   and a desktop.

Never present a stock pair as one customer's car. If only one side is real, do not use the slider.

### Swapping a photo

1. Pick a frame with no readable licence plate, no brand badge as the subject and no identifiable
   face. Warm or neutral light, never a black studio void.
2. Export WebP. Hero about 1600px wide, every below-fold photo about 1000px wide, story photos
   1280 to 1400px wide and under 150 KB, with the subject centred because CSS crops them.
3. Save it in `public/assets/images/` and update the matching entry in `data/site.js`:

   ```js
   hero: {
     src: 'public/assets/images/your-hero.webp',
     width: 1600,
     height: 2400,
     alt: 'What is in the frame, not what the shop sells',
     credit: { name: 'Photographer', url: 'https://unsplash.com/photos/...' }
   }
   ```

4. Set `width` and `height` to the real pixel size so the page reserves space before the image
   loads. Keep `loading="lazy"` on everything below the fold; the hero stays eager with
   `fetchpriority="high"`.
5. Update `CREDITS.md`, then run `npm run build`.

The shipping photos are atmosphere for a sample template. They are never presented as the shop's
own before/after work. Replace them with the shop's real detail photos when those exist.

### What to replace on each page

| Page | Replace |
| --- | --- |
| Home (`index.html`) | Hero, strip, before/after pair, story photos, package names and prices, sample reviews, map. The quick quote reads `quote.*`. The track strip before the FAQ uses `ui.trackLabel` and `ui.trackPlaceholder`. |
| Services (`services.html`) | The four `quote.services` entries: `name`, `who`, `pageIncludes`, `photo` and `prices`. Keep the ids `wash`, `polish`, `ceramic` and `interior`, or update every reference (quick quote, service links, `booking.html?service=`). |
| Gallery (`gallery.html`) | The same `photos.*` files and captions as the home page. The grid and the GLightbox captions read from one entry, so swap the file and its `caption`/`alt` together. |
| Contact (`contact.html`) | Address, hours, phone, WhatsApp, email, the map link and `pages.contact.form`. The form sends nothing by itself: it opens WhatsApp with the message, and offers mailto as the second option. |
| Booking (`booking.html`) | The request form and its copy: `pages.booking.form`, `times[]`, `errors`, `success` and `error`, plus the service, vehicle, location and time ids shared with the API. The success panel shows the tracking code, Copy, Track link, and WhatsApp with the code. |
| Tracking (`tracking.html`) | `pages.tracking.*` (heading, lede, input label, button, status labels, stepper copy, timeline labels, estimated ready, CTA buttons), `tracking.prefix` for the code format, and the eight customer status labels (`new` through `cancelled`). |

## 4. Check before launch

- Phone, WhatsApp and email open the right apps on a real phone.
- Address and hours match the shop, including holiday hours.
- Every `Sample price` and `Sample review` is replaced or removed.
- The `Template preview` disclaimer is removed only when nothing is a placeholder.
- Privacy and analytics: verify the consent banner, the `privacy.html` page and the footer "Privacy choices" link. Confirm `ANALYTICS_SALT` and `CRON_SECRET` are set and the purge cron runs.
- `seo.title` and `seo.description` name the real shop and city.
- Colours still pass contrast: body text on bone, bone text on teal, copper on deep teal only.
- Fonts load, or the fallback stack is acceptable.
- Visit 390px and 1280px widths. Check the footer Talk row, the mobile bar and the menu.
- Tab through the page. The skip link, menu, language toggle and links must show a focus ring.
- Walk the quick quote with the keyboard at 390px and 1280px. Each step must announce itself, Back
  must return to the previous step, and both result actions must clear the sticky bar.
- Follow Book this and confirm the URL carries `vehicle` and `service`. Open the WhatsApp link on a
  phone and check the prefilled message.
- Turn on reduced motion. The photo, headline, note, quote and all three story scenes must be
  visible without animation, and the price must appear at its final value.
- Scroll the Sun, Rain and Salt story on a phone and a desktop. Desktop pins once and scrubs Sun
  to Rain to Salt; the three buttons jump to each scene; mobile stacks all three with no pin.
- Run the site with JavaScript disabled once. The generated HTML should still show the shop name,
  phone, address, hours, page copy and all three story scenes.
- shop.timezone in data/site.js is set (default America/New_York) and matches the shop's actual
  timezone, driving analytics day buckets, "New today", date ranges and CSV day grouping with DST-
  correct bounds.
- /api/health reports booleans for the analytics_events, facebook_events and settings tables and for
  ANALYTICS_SALT, CRON_SECRET, META_CAPI_TOKEN and GTM_API_SECRET (set or not set, never values).
- Active states verified: links have `aria-current="page"`, tabs have `role="tab"` +
  `aria-selected`, filters/toggles have `aria-pressed`; styling driven by the same attribute so
  assistive tech and visual appearance always agree (especially admin drawer current item, in-page
  tab groups, and public header current-page styling).

## 5. Deploy

Deploy by uploading the repository root to Vercel, or import the Git repository. Vercel serves the
`public/` directory from the CDN and routes `/api/*` to the FastAPI function at `api/index.py`;
admin pages live at `public/admin/*.html`, so their URLs are `/admin/*.html`.

Run `supabase/schema.sql` in the Supabase SQL editor first: it creates `bookings`, `booking_events`,
`admins` and `rate_limits` with RLS enabled and no public policies.

Add these env var names in Vercel project settings (names only, never values):

- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `JWT_SECRET` (required for admin login in live mode; any long random string)
- `DEMO_MODE` (optional; demo is automatic when the Supabase pair is missing)
- `SITE_ORIGIN` (optional; enables CORS when the site and API are on different hosts)
- `ANALYTICS_SALT` (long random string; required for daily-salted IP/UA hashing. If unset, no hashes are stored)
- `CRON_SECRET` (protects `GET /api/cron/analytics-purge`; Vercel Cron sends it as a bearer token)
- `META_CAPI_TOKEN` (server-only Conversions API token from Meta Events Manager, never commit or store in the DB)
- `GTM_API_SECRET` (server-only GA4 Measurement Protocol secret; Vercel env var only, never committed to DB or shown in UI; the UI shows set/not set)

Without the Supabase pair the API runs in demo mode: `POST /api/bookings`
returns a sample tracking code with `demo: true`, nothing is written, and the tracking page offers
sample codes as chips.

## Google Maps embed per shop

The Google Maps embed URL and address are configured in `data/site.js` under `map.embedUrl` and
`map.address`.

1. **Copy the embed src** — Go to Google Maps, find the shop's address, click **Share** → **Embed a
   map**, and copy the `<iframe src="...">` URL. Paste it into `data/site.js` as
   `map.embedUrl`. If the shop has no map yet, leave the field empty — an address-only card will
   appear instead of an iframe. The map loads on page open (lazy iframe).
2. **Update the address used by the search link** — the "Open in Google Maps" link uses the same
   address string. Ensure `map.address` in `data/site.js` matches the city/state used for the embed
   so the link (`https://www.google.com/maps/search/?api=1&query=<address>`) resolves correctly.
3. **Privacy note** — `privacy.html` now states that the Google Maps map shares data with Google
   and loads on page open, while analytics, Facebook/Meta and Google Tag Manager stay strictly
   behind consent (Decline loads none of those). The consent banner and `privacy.html` copy live in
   `data/site.js` under `pages.privacy.*`. Review the EN/ES copy with a lawyer before launch; the
   default sample text states that Accept also allows Google Tag Manager / Google Analytics and Meta
   measurement / advertising, and that Decline loads none of them.

The Home nav entry (EN Home / ES Inicio) needs no rebrand step — the labels are plain strings
in the site nav array in `data/site.js` (EN "Home" / ES "Inicio"), and the `aria-current="page"`
state is driven by the home page route.

## Facebook Pixel setup per shop

To enable the Facebook Pixel and Conversions API for a shop:

1. **Create a Pixel in Meta Events Manager** — add a new data source, select "Web" as the connection method, and name it after the shop.
2. **Paste the Pixel ID in Admin > Facebook > Setup** — the admin page will read the `fb_pixel_id` setting from the settings table.
3. **Generate a Conversions API token** in Meta Events Manager and add it to Vercel as the `META_CAPI_TOKEN` env var (server-only, never committed to the DB or UI).
4. **(Optional) Set a test event code** in the `fb_test_event_code` setting if you want to test events without sending real data.
5. **Send a test event** from the admin Customers tab to verify the payload reaches Meta.
6. **Verify the domain** — the shop must own a verifiable domain; a `vercel.app` subdomain cannot be verified by Meta.
7. **Confirm the consent banner/privacy page** — ensure the consent banner (EN/ES, equal-weight Accept/Decline) and `privacy.html` copy are in place; privacy copy in `data/site.js` is sample text to review with a lawyer before launch.

The admin pages use daisyUI 4.12.24 (pinned from jsDelivr, the Tailwind 3 line) plus Tailwind
utilities, with preflight enabled in an admin-only inline config. The admin CSS is the
`[data-theme="gulf"]` palette map in `public/css/admin.css` and the single `[x-cloak]` rule;
restyle by changing that map or the daisyUI markup in `src/admin/*.html`, not by adding a second
admin stylesheet. The admin pages do not load the public `base.css`, `components.css` or
`animations.css`.

The admin preview is client-only. It keeps its mode flag in `sessionStorage` and
its sample data in `localStorage` (`gs_preview_v1`); nothing is sent to the server
and no demo credentials exist on the API. Set `preview.enabled` to false in
`data/site.js` for a real shop and run the build.

Admin pages live under `/admin/` and are never public: the HTML carries
`<meta name="robots" content="noindex">`, `vercel.json` adds `X-Robots-Tag: noindex, nofollow`, and
`public/robots.txt` disallows `/admin/`. `adminLink` only controls the convenience link; it does not
change those rules.

## Google Tag Manager setup per shop

To enable the Google Tag Manager and server-side GA4 forwarding for a shop:

1. **Create a GTM web container** in Google Tag Manager, add the standard PageView trigger on all pages, and the following custom events: `click_call`, `click_whatsapp`, `booking_open`, `quote_start`, `quote_result`, `booking_submit` (with `event_id`), `track_lookup` (with `has_code` flag). Paste the container ID in Admin > Google Tag Manager.
2. **(Optionally) Create a GA4 property and server container** — set the `gtm_server_url` and `gtm_measurement_id` in the admin settings. The server container forwards events to GA4 via the Measurement Protocol when browser tags are blocked.
3. **Add `GTM_API_SECRET`** to the Vercel env vars (server-only, never committed to the DB or shown in the UI; the UI displays set/not set).
4. **Send a test event** from the Admin > Google Tag Manager page and verify the event appears in GA4 Real-time reports and the GTM Preview mode.
5. **Note that server-side forwarding still works when browser tags are blocked** — this is the primary privacy benefit: no full IP or User-Agent is forwarded to GA4, only the hashed/client-id, page location, referrer, language, UTM and scalar extras.
6. **Keep the privacy copy honest** — the site's consent banner and privacy page already state that no full IP/UA is forwarded; GTM server forwarding respects this by design (only `client_id` = `visitor_id`, never raw IP or UA).

Local dev: `python3 scripts/dev.py` runs uvicorn and serves the static site (css/js/assets and `public/`
HTML pages) on `0.0.0.0:8000` for phone testing. `vercel.json` provides security headers only
(`X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`,
`X-Frame-Options: SAMEORIGIN`); no CSP because the site depends on the Tailwind Play CDN, Alpine,
GSAP, GLightbox and the OpenStreetMap iframe.

## Adding a page

1. Copy a small page such as `src/booking.html` to `src/new-page.html`.
2. Keep the shared partials: `site-head`, `site-header`, `site-footer`, `mobile-bar`, `site-scripts`.
3. Use `{{shop.name}}`, `{{contact.phoneDisplay}}` and the other tokens instead of hard-coded facts.
   Page-specific copy goes under `pages.newPage` in `data/site.js`; the build gives each template
   its own `page` scope and marks the matching nav item as the current page.
4. Run `npm run build`. A matching root HTML file is generated.
