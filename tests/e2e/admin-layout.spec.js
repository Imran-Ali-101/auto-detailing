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

async function sheetList(page) {
  return page.evaluate(() => Array.from(document.styleSheets).map((sheet) => sheet.href || 'inline'));
}

async function geometry(page) {
  return page.evaluate(() => {
    const rect = (el) => (el ? el.getBoundingClientRect() : null);
    const inViewport = (r) => r && r.right > 0 && r.bottom > 0 && r.left < window.innerWidth && r.top < window.innerHeight;
    const overlaps = (a, b) => a && b && !(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top);
    const banner = document.querySelector('#admin-preview-banner');
    const header = document.querySelector('.drawer-content header');
    const title = document.querySelector('.drawer-content h1');
    const links = Array.from(document.querySelectorAll('.drawer-side a, .drawer-side button')).map((el) => {
      const style = getComputedStyle(el);
      return {
        text: el.textContent.trim().slice(0, 20),
        inViewport: style.visibility !== 'hidden' && style.display !== 'none' && inViewport(rect(el))
      };
    });
    const blackBorders = [];
    document.querySelectorAll('body *').forEach((el) => {
      const style = getComputedStyle(el);
      const widths = [style.borderTopWidth, style.borderRightWidth, style.borderBottomWidth, style.borderLeftWidth].map(Number);
      if (Math.max(...widths) <= 0) return;
      const colors = [style.borderTopColor, style.borderRightColor, style.borderBottomColor, style.borderLeftColor];
      if (colors.some((color) => color === 'rgb(0, 0, 0)')) {
        blackBorders.push(el.tagName + '.' + String(el.className).slice(0, 60));
      }
    });
    return {
      bannerHeader: overlaps(rect(banner), rect(header)),
      bannerTitle: overlaps(rect(banner), rect(title)),
      linksInViewport: links.filter((link) => link.inViewport).map((link) => link.text),
      blackBorders,
      overflow: document.documentElement.scrollWidth > window.innerWidth,
      drawerChecked: document.querySelector('.drawer-toggle') ? document.querySelector('.drawer-toggle').checked : null
    };
  });
}

function expectOnlyAdminSheets(sheets) {
  const allowed = [
    /fonts\.googleapis\.com/,
    /daisyui@4\.12\.24/,
    /\/css\/brand\.css$/,
    /\/css\/tokens\.css$/,
    /\/css\/admin\.css$/,
    /^inline$/
  ];
  for (const sheet of sheets) {
    expect(allowed.some((pattern) => pattern.test(sheet)), `unexpected stylesheet: ${sheet}`).toBe(true);
  }
  expect(sheets.some((sheet) => /base\.css|components\.css|animations\.css/.test(sheet))).toBe(false);
  expect(sheets.some((sheet) => /daisyui@4\.12\.24/.test(sheet))).toBe(true);
}

test('the admin loads only its own stack and keeps soft borders', async ({ page }) => {
  await page.goto('/admin/login.html');
  expectOnlyAdminSheets(await sheetList(page));
  expect((await geometry(page)).blackBorders).toEqual([]);

  await enterPreview(page);
  expectOnlyAdminSheets(await sheetList(page));
  const closed = await geometry(page);
  expect(closed.blackBorders).toEqual([]);
  // The sidebar is permanent from 1024px; below that the drawer must be shut.
  if (page.viewportSize().width < 1024) expect(closed.linksInViewport).toEqual([]);
  expect(closed.overflow).toBe(false);
  expect(closed.bannerHeader).toBe(false);
  expect(closed.bannerTitle).toBe(false);

  await page.evaluate(() => window.scrollTo(0, 240));
  const scrolled = await geometry(page);
  expect(scrolled.bannerHeader).toBe(false);
  expect(scrolled.bannerTitle).toBe(false);

  await page.goto('/admin/settings.html');
  await page.locator('#settings-current').waitFor();
  expectOnlyAdminSheets(await sheetList(page));
  const settings = await geometry(page);
  expect(settings.blackBorders).toEqual([]);
  expect(settings.overflow).toBe(false);
  expect(settings.bannerHeader).toBe(false);
  expect(settings.bannerTitle).toBe(false);
});

test('the open drawer holds the sidebar links and Escape closes it', async ({ page }) => {
  await enterPreview(page);
  if (!(await page.locator('.drawer-content .btn-square').isVisible())) return;

  await page.locator('.drawer-content .btn-square').first().click();
  await expect.poll(async () => (await geometry(page)).linksInViewport.length).toBeGreaterThan(0);
  await page.keyboard.press('Escape');
  await expect.poll(async () => (await geometry(page)).linksInViewport).toEqual([]);
});
