# Design

## Direction

Calm, sunlit, local. The reference is a photographer's light test taped to a studio wall,
not a car forum, not a SaaS landing page. One large surface holds the light; everything else
is quiet type on a warm off-white page. The studio writes and speaks like a person.

Three things should be recognisable at a glance:

1. A bone page with deep Gulf teal ink and one small copper accent.
2. Outfit set very large with tight tracking, against Plus Jakarta Sans at reading size.
3. A single soft light panel in the hero: grain, a horizon line, a sun, one pass of light,
   and a clean side-view car in warm paint.

Deliberately absent: black backgrounds, red accents, carbon fibre, chrome UI effects, neon, checkered
flags, stock tool icons, gradient headlines, stat rows, eyebrow labels, monospace captions.

## Palette

Light theme only for now. Roles are named so dark mode can be added later without touching components.
The hex values below are the shipped defaults; edit them in `data/site.json` and run the build.

| Token | Hex | Role |
| --- | --- | --- |
| `--bone` | `#F1F2EC` | Page background. A limestone white with a green cast, not cream. |
| `--paper` | `#FBFBF7` | Raised surfaces, mobile menu, sticky bar. |
| `--ink` | `#15211F` | Headings and body text. Near-black with a green undertone. |
| `--ink-soft` | `#4F5D59` | Secondary text. 6.3:1 on bone. |
| `--ink-faint` | `#79847F` | Small non-essential text only. |
| `--teal` | `#14575B` | Primary buttons, brand marks, links. 7.4:1 on bone. |
| `--teal-deep` | `#0B3639` | Footer, button hover, strong bands. |
| `--copper` | `#B4693F` | Small accents, focus rings, the sun. Never body text. |
| `--copper-light` | `#D89B72` | Copper on dark teal only. |
| `--line` | `#DADDD3` | Hairlines and borders. |
| `--line-strong` | `#C4C9BC` | Underlines that need to read as structure. |

WhatsApp and phone actions get the same visual weight. Teal is the only action colour,
so the page does not turn into a wall of buttons.

## Type

- **Display: Outfit** 500 and 600. Tight tracking (`-0.035em`) at large sizes, line-height 0.94.
- **Body and UI: Plus Jakarta Sans** 400, 500, 600. Base 17px, line-height 1.6.
- Scale: 13, 15, 17, 18, 20, 32, 46, 84, fluid with `clamp()`.
- Headings are sentence case. No all-caps labels. No letter-spaced micro type.
- Line length: 34 to 38 characters for the hero lede, 62 to 66 for body paragraphs.

## Hero art

The panel is one square of Tampa light: warm sky at the top, a copper sun just above the
horizon, deep teal water, and a pale gold coupe in side view on the near edge. The car is
drawn in SVG, not a photograph. Its paint carries a warm sky reflection on the roof and a teal
water reflection along the lower body; a single clipped highlight travels across the paint on
load. The car is deliberately simple: one sweeping roofline, one side window, large silver
wheels, slim lights. No badges, no spoilers, no cartoon outlines.

## Space and layout

- Spacing scale: 4, 8, 12, 16, 24, 32, 48, 64, 96, 128.
- Page gutter: `clamp(20px, 5vw, 56px)`. Content width 1200px.
- Section rhythm: `clamp(64px, 9vw, 128px)`.
- Everything is left aligned on a single optical line. No centred hero, no centred section text.
- Desktop hero: 55 by 45 split, copy left, light panel right, panel bottom aligned to the lede.
- Mobile order: headline, lede, studio line, light panel. Panel is wide, not tall.

## Radius and depth

- `--r-sm` 8px, `--r-md` 12px, `--r-lg` 20px. Buttons 10px. No pill buttons on desktop.
- Depth is almost flat. One soft long shadow under the light panel; one hairline at a time.
- The header is solid bone so moving content never bleeds through it. The sticky mobile bar uses a light blur because it sits over scrolling content.

## Buttons and links

- Primary: solid teal, bone text, 44px tall, 10px radius, 1px press movement.
- Secondary: transparent with a `--line-strong` border.
- Text links: underline from the line colour, copper on hover. No arrows appended to labels.
- Nav links: 1.5px copper underline that grows from the left on hover. Current page keeps it.
- Focus: 2px copper outline, 3px offset, visible on bone, paper and teal.

## Motion

Quiet and physical, like light moving across a panel. One orchestrated page load:
header settles, headline lines rise out of their masks, lede follows, the light panel fades
in, the car settles, then one soft highlight passes across the water and a second, tighter
highlight crosses the car paint. 600 to 1200ms, `cubic-bezier(.16,1,.3,1)`.
No fade-up on every section. Scroll motion only where it explains something.
The sun drifts by 2 to 3 percent on a 14 second loop, barely visible.
Everything is disabled under `prefers-reduced-motion`.

## Do

- Keep one idea per screen and let space do the work.
- Use real Tampa references: sun, rain, salt air, Hillsborough County, the bay.
- Write numbers as ranges in plain dollars. No fake precision.
- Test at 390px first, in bright light, one thumb.

## Don't

- No dark theme, dark sections or inverted cards.
- No red, orange gradients, chrome, gloss or checker plate.
- No eyebrow labels, numbered steps outside real sequences, or 01 and 02 decoration.
- No emoji icons. No star ratings or review counts until real ones exist.
- No headline ending in a full stop.
- No em dashes in marketing prose.
- No invented proof of any kind.

## Rebranding checklist

Edit `data/site.json` for the shop name, tagline, phone, WhatsApp number, email, address,
hours, service areas, packages, prices, reviews, social links, colours, fonts and SEO copy.
Replace `assets/favicon.svg`. Then run `npm run build` and commit the generated HTML and
`css/brand.css`. The full checklist lives in `REBRAND.md`.

## Dark mode slot

`tokens.css` keeps semantic roles (`--bg`, `--surface`, `--text`, `--line`) mapped to the light
palette in `:root`. A future `[data-theme="dark"]` block remaps only those roles. Components
already consume roles, so no component changes should be needed.
