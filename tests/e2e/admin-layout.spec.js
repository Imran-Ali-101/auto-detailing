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

test('admin shell is responsive, non-overlapping, and persists collapse across breakpoints', async ({ page }) => {
  await enterPreview(page);

  const hamburger = page.locator('button[aria-controls="admin-nav"]');

  const readShell = async () => page.evaluate(() => {
    const rect = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
    };
    const aside = document.getElementById('admin-nav');
    const content = document.querySelector('.drawer-content');
    const a = rect(aside);
    const c = rect(content);
    const style = aside ? getComputedStyle(aside) : null;
    const asideVisible = !!(a && style && style.display !== 'none' && style.visibility !== 'hidden' && a.width > 0 && a.height > 0 && a.right > 0 && a.left < window.innerWidth);
    return {
      vw: window.innerWidth,
      sw: document.documentElement.scrollWidth,
      aside: a,
      content: c,
      asideVisible,
      asideOffCanvas: !!(a && (a.right <= 1 || a.left < -1)),
      overlap: !!(a && c && asideVisible && a.right > c.left + 2)
    };
  });

  for (const width of [390, 768, 980, 1280, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await expect.poll(async () => (await readShell()).vw).toBe(width);
    const s = await readShell();

    expect(s.sw, `horizontal overflow at ${width}px`).toBeLessThanOrEqual(s.vw + 1);
    expect(s.overlap, `aside overlaps content at ${width}px`).toBe(false);

    if (width < 768) {
      expect(s.asideOffCanvas || !s.asideVisible, `aside should be off-canvas at ${width}px`).toBe(true);
      await expect(hamburger).toBeVisible();
    } else {
      expect(s.asideVisible, `aside should be visible at ${width}px`).toBe(true);
      expect(s.aside.left, `aside left at ${width}px`).toBeGreaterThanOrEqual(-1);
      if (s.aside && s.content) {
        expect(s.aside.right, `aside/content gap at ${width}px`).toBeLessThanOrEqual(s.content.left + 2);
      }
      if (width < 1024) {
        expect(s.aside.width).toBeGreaterThan(60);
        expect(s.aside.width).toBeLessThan(90);
      } else {
        expect(s.aside.width).toBeGreaterThan(240);
        expect(s.aside.width).toBeLessThan(272);
      }
    }
  }

  const assertAlerts = async (width) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/admin/facebook.html');
    const welcome = page.locator('#admin-preview-welcome[open]');
    if (await welcome.count()) {
      await page.getByRole('button', { name: 'Explore the preview' }).click();
    }
    await page.locator('.alert:visible').first().waitFor();
    const result = await page.evaluate(() => {
      const visible = (el) => {
        if (!el) return false;
        const r = el.getBoundingClientRect();
        const s = getComputedStyle(el);
        return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0;
      };
      const rect = (el) => {
        const r = el.getBoundingClientRect();
        return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
      };
      const alerts = Array.from(document.querySelectorAll('.alert')).filter(visible);
      return alerts.map((alert) => {
        const icon = Array.from(alert.querySelectorAll('[data-lucide], svg, i')).find(visible) || null;
        const textCandidates = Array.from(alert.querySelectorAll('span, p, div')).filter((el) => {
          if (!visible(el)) return false;
          if (icon && (el === icon || el.contains(icon) || icon.contains(el))) return false;
          if (el.querySelector('button, a')) return false;
          return (el.textContent || '').trim().length > 0;
        });
        const text = textCandidates.find((el) => /flex-1|flex-auto/.test(el.className || '')) || textCandidates[0] || null;
        return {
          icon: icon ? rect(icon) : null,
          text: text ? rect(text) : null,
          textSnippet: text ? (text.textContent || '').trim().slice(0, 40) : null
        };
      });
    });
    expect(result.length, `no visible alerts at ${width}px`).toBeGreaterThan(0);
    for (const item of result) {
      expect(item.icon, `alert icon missing at ${width}px for "${item.textSnippet}"`).toBeTruthy();
      expect(item.text, `alert text missing at ${width}px`).toBeTruthy();
      expect(item.icon.right, `icon not left of text at ${width}px (${item.textSnippet})`).toBeLessThanOrEqual(item.text.left + 2);
      expect(Math.abs(item.icon.top - item.text.top), `icon not first-line aligned at ${width}px (${item.textSnippet})`).toBeLessThanOrEqual(12);
    }
  };

  await assertAlerts(390);
  await assertAlerts(1280);

  await page.goto('/admin/index.html');
  {
    const welcome = page.locator('#admin-preview-welcome[open]');
    if (await welcome.count()) {
      await page.getByRole('button', { name: 'Explore the preview' }).click();
    }
    await page.locator('.admin-order-card:visible').first().waitFor();
  }

  await page.setViewportSize({ width: 1280, height: 900 });
  await expect.poll(async () => (await readShell()).vw).toBe(1280);
  const collapseToggle = page.getByRole('button', { name: /collapse sidebar|expand sidebar/i });
  await expect(collapseToggle).toBeVisible();
  await collapseToggle.click();
  await expect.poll(async () => (await readShell()).aside.width).toBeLessThan(90);
  await expect.poll(async () => (await readShell()).aside.width).toBeGreaterThan(60);
  await page.reload();
  {
    const welcome = page.locator('#admin-preview-welcome[open]');
    if (await welcome.count()) {
      await page.getByRole('button', { name: 'Explore the preview' }).click();
    }
    await page.locator('.admin-order-card:visible').first().waitFor();
  }
  await expect.poll(async () => (await readShell()).aside.width).toBeLessThan(90);
  await expect.poll(async () => (await readShell()).aside.width).toBeGreaterThan(60);
  await page.getByRole('button', { name: /collapse sidebar|expand sidebar/i }).click();
  await expect.poll(async () => (await readShell()).aside.width).toBeGreaterThan(240);
  await expect.poll(async () => (await readShell()).aside.width).toBeLessThan(272);

  await page.setViewportSize({ width: 390, height: 900 });
  await page.goto('/admin/index.html');
  {
    const welcome = page.locator('#admin-preview-welcome[open]');
    if (await welcome.count()) {
      await page.getByRole('button', { name: 'Explore the preview' }).click();
    }
    await page.locator('.admin-order-card:visible').first().waitFor();
  }
  await page.locator('.admin-order-card:visible').first().click();
  await page.locator('#admin-order-dialog[open]').waitFor();
  await expect.poll(async () => page.evaluate(() => document.querySelectorAll('#admin-order-dialog ul.space-y-4 > li').length)).toBeGreaterThan(0);
  const timeline = await page.evaluate(() => {
    const rect = (el) => {
      const r = el.getBoundingClientRect();
      return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
    };
    const row = document.querySelector('#admin-order-dialog ul.space-y-4 > li');
    if (!row) return null;
    const dot = row.querySelector(':scope > span');
    const text = row.querySelector(':scope > div');
    return {
      dot: dot ? rect(dot) : null,
      text: text ? rect(text) : null
    };
  });
  expect(timeline, 'no timeline row found').toBeTruthy();
  expect(timeline.dot, 'timeline dot missing').toBeTruthy();
  expect(timeline.text, 'timeline text missing').toBeTruthy();
  expect(timeline.dot.right, 'dot not left of text').toBeLessThanOrEqual(timeline.text.left + 2);
  expect(Math.abs(timeline.dot.top - timeline.text.top), 'dot not aligned with text row').toBeLessThanOrEqual(20);
});
