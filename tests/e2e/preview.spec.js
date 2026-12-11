import { expect, test } from '@playwright/test';

const PREVIEW_STORE = 'gs_preview_v1';

async function enterPreview(page) {
  await page.goto('/admin/login.html');
  await page.getByRole('button', { name: 'Preview the dashboard' }).click();
  await page.waitForURL('**/admin/index.html');
  const welcome = page.locator('#admin-preview-welcome[open]');
  if (await welcome.count()) {
    await page.getByRole('button', { name: 'Explore the preview' }).click();
  }
  await page.locator('.admin-order-card:visible').first().waitFor();
}

function readStore(page) {
  return page.evaluate((key) => JSON.parse(window.localStorage.getItem(key) || 'null'), PREVIEW_STORE);
}

test('preview shows seeded orders and never calls the admin API or renders live data', async ({ page }) => {
  const liveName = 'LIVE DATABASE CUSTOMER';
  const calls = [];
  let counting = false;

  await page.goto('/admin/login.html');
  await page.waitForLoadState('networkidle');

  await page.route('**/api/admin/**', (route) => {
    const url = route.request().url();
    if (url.includes('/me')) {
      return route.fulfill({ json: { ok: true, email: 'live@example.com', must_change_password: false } });
    }
    if (url.includes('/summary')) {
      return route.fulfill({ json: { ok: true, counts: { new: 1 }, todayNew: 1 } });
    }
    return route.fulfill({
      json: {
        ok: true,
        items: [{ id: 'live-1', tracking_code: 'GS-LIVE-0001', name: liveName, status: 'new', vehicle: 'sedan', service: 'wash', preferred_date: '2026-12-11' }],
        page: 1,
        perPage: 20,
        hasMore: false
      }
    });
  });
  page.on('request', (request) => {
    if (counting && request.url().includes('/api/admin/')) calls.push(request.url());
  });

  counting = true;
  await page.getByRole('button', { name: 'Preview the dashboard' }).click();
  await page.waitForURL('**/admin/index.html');
  await page.locator('#admin-preview-welcome[open]').waitFor();
  await page.getByRole('button', { name: 'Explore the preview' }).click();
  await page.locator('.admin-order-card:visible').first().waitFor();

  await expect(page.locator('#admin-preview-banner')).toContainText('Preview dashboard.');
  await expect(page.locator('.admin-mode-badge')).toContainText('PREVIEW');
  await expect(page.getByText(liveName)).toHaveCount(0);

  const store = await readStore(page);
  expect(store.version).toBe(1);
  expect(store.sections.orders.items).toHaveLength(14);
  expect(store.sections.orders.items.every((order) => order.tracking_code.startsWith('GS-DEMO-'))).toBe(true);

  expect(calls).toEqual([]);
});

test('a preview status change survives a reload and reset restores the seed', async ({ page }) => {
  await enterPreview(page);

  await page.locator('.admin-order-card:visible').first().click();
  await page.locator('#admin-order-dialog[open]').waitFor();
  const code = (await page.locator('#admin-order-title').textContent()).trim();
  const current = await page.locator('#admin-status-select').inputValue();
  const next = current === 'confirmed' ? 'in_progress' : 'confirmed';

  await page.selectOption('#admin-status-select', next);
  await page.fill('#admin-customer-note', 'Preview customer note');
  await page.fill('#admin-internal-notes', 'PREVIEW E2E MARKER');
  await page.getByRole('button', { name: /Save changes/ }).click();
  await expect(page.locator('.toast .alert-success')).toBeVisible();

  await page.reload();
  await page.locator('.admin-order-card:visible').first().waitFor();
  await page.locator('.admin-order-card:visible').filter({ hasText: code }).first().click();
  await page.locator('#admin-order-dialog[open]').waitFor();

  await expect(page.locator('#admin-status-select')).toHaveValue(next);
  await expect(page.locator('#admin-internal-notes')).toHaveValue('PREVIEW E2E MARKER');
  await expect(page.locator('.admin-event-note').filter({ hasText: 'Preview customer note' })).toHaveCount(1);
  await page.keyboard.press('Escape');

  await page.getByRole('button', { name: 'Reset sample data' }).click();
  await page.locator('.admin-order-card:visible').first().waitFor();
  const store = await readStore(page);
  expect(store.sections.orders.items).toHaveLength(14);
  expect(store.sections.orders.items.some((order) => (order.internal_notes || '').includes('PREVIEW E2E MARKER'))).toBe(false);
});

test('the tracking page reads a GS-DEMO status from the preview store', async ({ page }) => {
  await enterPreview(page);

  await page.locator('.admin-order-card:visible').first().click();
  await page.locator('#admin-order-dialog[open]').waitFor();
  const code = (await page.locator('#admin-order-title').textContent()).trim();
  await page.selectOption('#admin-status-select', 'confirmed');
  await page.getByRole('button', { name: /Save changes/ }).click();
  await expect(page.locator('.toast .alert-success')).toBeVisible();
  await page.keyboard.press('Escape');

  await page.goto('/tracking.html?code=' + encodeURIComponent(code));
  await expect(page.locator('.tracking-current')).toHaveText('Confirmed');
});

test('preview.enabled=false removes every preview surface', async ({ page }) => {
  await page.route('**/admin/login.html', async (route) => {
    const response = await route.fetch();
    const body = (await response.text()).replace('data-preview-enabled="true"', 'data-preview-enabled="false"');
    await route.fulfill({ response, body });
  });
  await page.goto('/admin/login.html');
  await expect(page.getByRole('button', { name: 'Preview the dashboard' })).toHaveCount(0);
  await expect(page.locator('#admin-preview-banner')).toHaveCount(0);
  await expect(page.locator('#admin-preview-welcome')).toHaveCount(0);

  await page.route('**/index.html', async (route) => {
    const response = await route.fetch();
    const body = (await response.text()).replace('name="gs-preview" content="true"', 'name="gs-preview" content="false"');
    await route.fulfill({ response, body });
  });
  await page.goto('/index.html');
  await expect(page.locator('#preview-nudge')).toHaveCount(0);
  await expect(page.locator('[data-preview-ui]')).toHaveCount(0);
});

test('the public preview card appears after 60s of visible time, then waits 24h after dismissal', async ({ page }) => {
  await page.clock.install();
  await page.goto('/index.html');
  await page.evaluate(() => {
    window.sessionStorage.clear();
    window.localStorage.removeItem('gs_nudge_dismissed_at');
  });
  await page.reload();

  await page.clock.fastForward(59000);
  await expect(page.locator('#preview-nudge')).toBeHidden();
  await page.clock.fastForward(2000);
  await expect(page.locator('#preview-nudge')).toBeVisible();
  expect(await page.evaluate(() => document.activeElement === document.body)).toBe(true);

  await page.keyboard.press('Escape');
  await expect(page.locator('#preview-nudge')).toBeHidden();

  await page.evaluate(() => window.sessionStorage.clear());
  await page.reload();
  await page.clock.fastForward(61000);
  await expect(page.locator('#preview-nudge')).toBeHidden();

  await page.clock.fastForward(24 * 60 * 60 * 1000);
  await page.evaluate(() => window.sessionStorage.clear());
  await page.reload();
  await page.clock.fastForward(61000);
  await expect(page.locator('#preview-nudge')).toBeVisible();
});

test('the public preview card never shows over another dialog', async ({ page }) => {
  await page.clock.install();
  await page.goto('/index.html');
  await page.evaluate(() => {
    window.sessionStorage.clear();
    window.localStorage.removeItem('gs_nudge_dismissed_at');
    const dialog = document.createElement('dialog');
    dialog.id = 'e2e-dialog';
    dialog.textContent = 'Another dialog';
    document.body.appendChild(dialog);
    dialog.showModal();
  });

  await page.clock.fastForward(61000);
  await expect(page.locator('#preview-nudge')).toBeHidden();

  await page.evaluate(() => document.getElementById('e2e-dialog').close());
  await page.clock.fastForward(2000);
  await expect(page.locator('#preview-nudge')).toBeVisible();
});

test('the public preview card respects reduced motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.clock.install();
  await page.goto('/index.html');
  await page.evaluate(() => {
    window.sessionStorage.clear();
    window.localStorage.removeItem('gs_nudge_dismissed_at');
  });
  await page.reload();
  await page.clock.fastForward(61000);
  await expect(page.locator('#preview-nudge')).toBeVisible();
  expect(await page.locator('#preview-nudge').evaluate((el) => getComputedStyle(el).transitionDuration)).toBe('0s');
});
