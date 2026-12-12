import { expect, test } from '@playwright/test';

async function enterPreview(page) {
  await page.goto('/admin/login.html');
  await page.evaluate(() => window.sessionStorage.clear());
  await page.reload();
  await page.getByRole('button', { name: 'Preview the dashboard' }).click();
  await page.waitForURL('**/admin/index.html');
  const welcome = page.locator('#admin-preview-welcome[open]');
  if (await welcome.count()) {
    await page.getByRole('button', { name: 'Explore the preview' }).click();
  }
  await page.locator('.admin-order-card:visible').first().waitFor();
}

const ADMIN_PAGES = [
  { path: '/admin/index.html', href: '/admin/index.html' },
  { path: '/admin/analytics.html', href: '/admin/analytics.html' },
  { path: '/admin/facebook.html', href: '/admin/facebook.html' },
  { path: '/admin/gtm.html', href: '/admin/gtm.html' },
  { path: '/admin/messages.html', href: '/admin/messages.html' },
  { path: '/admin/settings.html', href: '/admin/settings.html' }
];

test('exactly one sidebar item is current on every admin page and it matches the page', async ({ page }) => {
  await enterPreview(page);
  for (const entry of ADMIN_PAGES) {
    await page.goto(entry.path);
    const current = page.locator('#admin-nav a[aria-current="page"]');
    await current.first().waitFor();
    await expect(current, entry.path).toHaveCount(1);
    await expect(current, entry.path).toHaveAttribute('href', entry.href);
  }
});

test('facebook tabs and analytics range tabs each have exactly one selected tab', async ({ page }) => {
  await enterPreview(page);

  await page.goto('/admin/facebook.html');
  const fbTabs = page.locator('[role="tablist"] [role="tab"]');
  await expect(fbTabs).toHaveCount(5);
  await expect(page.locator('[role="tablist"] [aria-selected="true"]')).toHaveCount(1);
  await fbTabs.nth(2).click();
  await expect(fbTabs.nth(2)).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('[role="tablist"] [aria-selected="true"]')).toHaveCount(1);

  await page.goto('/admin/analytics.html');
  const rangeTabs = page.locator('[role="tablist"] [role="tab"]');
  await expect(rangeTabs).toHaveCount(4);
  await expect(page.locator('[role="tablist"] [aria-selected="true"]')).toHaveCount(1);
  await rangeTabs.nth(1).click();
  await expect(rangeTabs.nth(1)).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('[role="tablist"] [aria-selected="true"]')).toHaveCount(1);
});

test('message filters have exactly one selected tab', async ({ page }) => {
  await enterPreview(page);
  await page.goto('/admin/messages.html');
  const filters = page.locator('[role="tablist"] [role="tab"]');
  await expect(filters).toHaveCount(4);
  await expect(page.locator('[role="tablist"] [aria-selected="true"]')).toHaveCount(1);
});

test('the active sidebar item has at least 4.5:1 text contrast', async ({ page }) => {
  await enterPreview(page);
  await page.goto('/admin/facebook.html');

  const measured = await page.evaluate(() => {
    function parseColor(raw) {
      const text = String(raw || '').trim();
      const oklch = text.match(/^oklch\(([\d.]+)(%?)\s+([\d.]+)\s+([\d.]+)(?:\s*\/\s*([\d.]+%?))?\)$/);
      if (oklch) {
        const L = parseFloat(oklch[1]) / (oklch[2] ? 100 : 1);
        const C = parseFloat(oklch[3]);
        const H = (parseFloat(oklch[4]) * Math.PI) / 180;
        const a = oklch[5] == null ? 1 : parseFloat(oklch[5]) / (String(oklch[5]).includes('%') ? 100 : 1);
        const oa = C * Math.cos(H);
        const ob = C * Math.sin(H);
        const l = L + 0.3963377774 * oa + 0.2158037573 * ob;
        const m = L - 0.1055613458 * oa - 0.0638541728 * ob;
        const s = L - 0.0894841775 * oa - 1.291485548 * ob;
        const ll = l * l * l;
        const mm = m * m * m;
        const ss = s * s * s;
        return [
          4.0767416621 * ll - 3.3077115913 * mm + 0.2309699292 * ss,
          -1.2684380046 * ll + 2.6097574011 * mm - 0.3413193965 * ss,
          -0.0041960863 * ll - 0.7034186147 * mm + 1.707614701 * ss,
          a
        ];
      }
      const rgb = text.match(/^rgba?\(([^)]+)\)$/);
      if (rgb) {
        const parts = rgb[1].split(/[\s,/]+/).filter(Boolean).map(Number);
        const alpha = parts.length > 3 ? parts[3] : 1;
        const lin = parts.slice(0, 3).map((v) => {
          const c = v / 255;
          return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
        });
        return [...lin, alpha];
      }
      return null;
    }

    const link = document.querySelector('#admin-nav a[aria-current="page"]');
    if (!link) return null;
    const fg = parseColor(getComputedStyle(link).color);
    const layers = [];
    let node = link;
    while (node && node !== document.documentElement) {
      const layer = parseColor(getComputedStyle(node).backgroundColor);
      if (layer) layers.push(layer);
      node = node.parentElement;
    }
    layers.push(parseColor(getComputedStyle(document.documentElement).backgroundColor) || [1, 1, 1, 1]);
    let bg = [1, 1, 1];
    for (let i = layers.length - 1; i >= 0; i--) {
      const [r, g, b, a] = layers[i];
      bg = [r * a + bg[0] * (1 - a), g * a + bg[1] * (1 - a), b * a + bg[2] * (1 - a)];
    }
    const luminance = (c) => 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
    return {
      textLum: luminance(fg),
      bgLum: luminance(bg),
      fontWeight: parseInt(getComputedStyle(link).fontWeight, 10) || 400
    };
  });

  expect(measured, 'active link should be measurable').not.toBeNull();
  const hi = Math.max(measured.textLum, measured.bgLum);
  const lo = Math.min(measured.textLum, measured.bgLum);
  const ratio = (hi + 0.05) / (lo + 0.05);
  expect(ratio).toBeGreaterThanOrEqual(4.5);
  expect(measured.fontWeight).toBeGreaterThanOrEqual(600);
});
