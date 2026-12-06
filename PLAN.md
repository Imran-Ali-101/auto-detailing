# Plan

A reusable one-shop website template for a premium auto detailing studio in Tampa, Florida.
Plain HTML, CSS and JavaScript. A small dependency-free Node script fills the static pages from
one data file. No framework, no runtime build, static hosting on Vercel.
All content is sample content. Phone numbers, addresses, hours, prices and reviews are placeholders and must be replaced per shop.

## Pages

1. `index.html` Home: short intro, the Tampa sun, rain and salt story, packages, reviews, service area, FAQ.
2. `services.html` What the studio does, explained for people who are not car people.
3. `gallery.html` Finished work and paint correction comparisons. Real photos added per shop.
4. `booking.html` Short booking form, ready for a Vercel function and Supabase later.
5. `contact.html` Address, hours, phone, WhatsApp, map.

## Files

```text
/
├── index.html              generated, committed
├── data/
│   └── site.json           single source: shop facts, brand, packages, reviews, UI labels
├── src/
│   ├── index.html          page template
│   └── partials/
│       ├── brand-mark.svg
│       └── hero-car.svg
├── build.mjs               zero-dependency generator
├── package.json
├── css/
│   ├── brand.css           generated from data/site.json
│   ├── tokens.css          semantic names, type scale, space, motion
│   ├── base.css            reset, typography, layout, focus, utilities
│   ├── components.css      header, nav, buttons, hero, footer, sticky bar
│   └── animations.css      motion rules and reduced-motion fallbacks
├── js/
│   ├── main.js             menu, language toggle, header state
│   └── animations.js       GSAP + ScrollTrigger page load and scroll work
├── assets/
│   └── favicon.svg
├── REBRAND.md
├── PLAN.md
└── DESIGN.md
```

GSAP 3.12.5 and ScrollTrigger 3.12.5 are loaded from jsDelivr with exact versions.
Fonts come from Google Fonts. No other external assets.

## Single source of truth

`data/site.json` holds the shop name, tagline, description, headline, phone, WhatsApp number,
email, address, hours, service areas, packages, prices, reviews, social links, brand colours,
fonts, SEO copy and interface labels.

`npm run build` reads `data/site.json` and writes the root HTML files plus `css/brand.css`.
Templates live in `src/`; generated files are committed, so the site works on any static host
without running Node at request time. The generated HTML contains real text, which keeps it
readable without JavaScript and available to search engines.

To rebrand the template, edit `data/site.json`, replace `assets/favicon.svg`, then run the build.
See `REBRAND.md` for the checklist.

## Build order

1. Foundation: tokens, base styles, header, footer, sticky mobile bar, home page shell, data layer and build script.
2. Hero: clear promise, car illustration, call and WhatsApp actions, quote request.
3. Three-step price estimate: vehicle size, condition, rough range. No email required to see a range.
4. Signature moment: one Sun, Rain and Salt scrub control.
5. Packages: three clear options, with a ceramic coating toggle.
6. Before and after slider.
7. Reviews, service area, FAQ.
8. Services, gallery, contact, booking pages.
9. Language toggle: English and Spanish across all copy.

## Signature moment

One horizontal scrub control, labelled Sun, Rain and Salt. Dragging it moves a single
painted panel through three Tampa conditions:

- **Sun**: warm light, a faded chalky patch on unprotected paint.
- **Rain**: cool blue cast, water sitting flat on bare paint and beading on protected paint.
- **Salt**: pale crystalline speckle along the lower edge, cleared by the coating.

One control, three states, no scrolling hijack. Built with CSS gradients and transforms,
driven by pointer events and `requestAnimationFrame`, so it holds up on a mid-range phone.
Under `prefers-reduced-motion` the control still works as a three-position switch with no easing.

## Content rules

- Sample content is written to be believable, never presented as measured fact.
- The 555 phone number, Sample Street address, prices and any reviews are clearly placeholders.
- No customer counts, years in business, awards or star ratings until the shop supplies them.
- Short screen copy ends without a full stop.
- Plain language. No ceramic chemistry, no telemetry, no car jargon without a translation.

## Not in this phase

Dark theme, real photography, booking backend, analytics. The token layer keeps a slot for dark mode.
