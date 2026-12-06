# Rebrand this template

One file holds the shop facts. Edit it, run the build, replace the favicon and any photos.

## 1. Edit `data/site.json`

| Area | Keys | Notes |
| --- | --- | --- |
| Shop | `shop.name`, `shop.tagline`, `shop.description`, `shop.studioLine`, `shop.headline` | Headline is an array, one line per entry. |
| SEO | `seo.title`, `seo.description` | Used in the title tag, meta description and Open Graph tags. |
| Phone | `contact.phoneDisplay`, `contact.phoneHref` | Display is what people read. Href is digits with country code, no spaces. |
| WhatsApp | `contact.whatsappDigits` | Country code plus number, digits only. No plus sign. |
| Email | `contact.email` | Use the shop's real address. |
| Address | `address.line1`, `address.line2`, `address.note` | Set `note` to an empty string once the address is real. |
| Hours | `hours[]` | Each row needs English and Spanish day and time strings. |
| Service area | `serviceAreas[]` | Used by the service-area section and mobile-service copy. |
| Packages | `packages[]` | Name, price, note, summary and includes. Replace every sample price. |
| Reviews | `reviews[]` | Replace the sample reviews with real ones, with permission. Remove the placeholder flag only then. |
| Social | `social[]` | Label and URL. The footer currently leaves these for the next phase; they are ready for the contact page. |
| Brand colour | `brand.colors` | Bone, paper, ink, teal, copper, lines and footer colours. Keep the same contrast relationships. |
| Fonts | `brand.fonts` | Family, weights and fallback stack for display and body. The Google Fonts URL is generated. |
| Interface labels | `ui` | Nav, call, book, menu, footer headings and the skip link, in English and Spanish. |
| Legal | `legal.disclaimer` | Keep the sample-content note until every placeholder is gone. |

The default content is deliberately fake:

- Phone `(813) 555-0147` uses the reserved 555 exchange.
- Email `hello@gulf.example` uses the reserved `.example` domain.
- Address `1200 Sample Street` is invented.
- Prices say `Sample price`.
- Reviews are labelled `Sample review`.

Do not present any of these as real customer proof.

## 2. Run the build

Requires Node 18 or newer. No packages.

```bash
npm run build
```

This writes:

- Root HTML files from `src/*.html`
- `css/brand.css` from the colour and font keys

Both are committed so the site still works on any static host without Node. Do not edit the
root HTML by hand; edit `src/index.html` or the page template, then rebuild.

## 3. Replace the mark and images

- `assets/favicon.svg`: the copper sun over a teal horizon. Replace it with the shop mark.
- `src/partials/brand-mark.svg`: the header and footer mark.
- `src/partials/hero-car.svg`: the hero car illustration. Keep the same viewBox and class names
  if you replace it, or adjust `.hero-car` in `css/components.css`.
- Gallery photos: add real work photos in the gallery phase. Never use stock cars as the shop's work.

## 4. Check before launch

- Phone, WhatsApp and email open the right apps on a real phone.
- Address and hours match the shop, including holiday hours.
- Every `Sample price` and `Sample review` is replaced or removed.
- The `Template preview` disclaimer is removed only when nothing is a placeholder.
- `seo.title` and `seo.description` name the real shop and city.
- Colours still pass contrast: body text on bone, bone text on teal, copper on deep teal only.
- Fonts load, or the fallback stack is acceptable.
- Visit 390px and 1280px widths. Check the footer Talk row, the mobile bar and the menu.
- Tab through the page. The skip link, menu, language toggle and links must show a focus ring.
- Turn on reduced motion. The car, headline and note must all be visible without animation.
- Run the site with JavaScript disabled once. The generated HTML should still show the shop name,
  phone, address, hours and page copy.

## 5. Deploy

Upload the repository root to Vercel, Netlify or any static host. There is no server build.
The booking form will need the `/api` function and Supabase keys in a later phase.

## Adding a page

1. Copy `src/index.html` to `src/services.html` or the new page name.
2. Keep the shared header, footer and script tags.
3. Use `{{shop.name}}`, `{{contact.phoneDisplay}}` and the other tokens instead of hard-coded facts.
4. Run `npm run build`. A matching root HTML file is generated.
