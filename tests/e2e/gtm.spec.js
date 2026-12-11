import { expect, test } from '@playwright/test';

async function enterPreview(page) {
  await page.goto('/admin/login.html');
  await page.getByRole('button', { name: 'Preview the dashboard' }).click();
  await page.waitForURL('**/admin/index.html');
  const welcome = page.locator('#admin-preview-welcome[open]');
  if (await welcome.count()) {
    await page.getByRole('button', { name: 'Explore the preview' }).click();
  }
}

async function dismissWelcome(page) {
  const welcome = page.locator('#admin-preview-welcome[open]');
  try {
    await welcome.waitFor({ state: 'visible', timeout: 1500 });
  } catch {
    if (!(await welcome.count())) return;
  }
  if (await welcome.count()) {
    await page.getByRole('button', { name: 'Explore the preview' }).click({ force: true });
    await expect(welcome).toBeHidden();
  }
}

async function goToPreviewGtm(page) {
  await enterPreview(page);
  await page.goto('/admin/gtm.html');
  await dismissWelcome(page);
}

test('preview page renders', async ({ page }) => {
  await goToPreviewGtm(page);

  await expect(page.getByText('Sample Google Tag Manager data. Nothing is sent to Google in preview.')).toBeVisible();
  await expect(page.locator('#gtm-container-id')).toHaveValue('GTM-XXXXXXX');
  await expect(page.locator('#gtm-measurement-id')).toHaveValue('G-XXXXXXX');

  await expect(page.getByText('GTM_API_SECRET')).toBeVisible();
  await expect(page.getByText(/\bset\b/i).first()).toBeVisible();
  await expect(page.locator('input[type="password"]')).toHaveCount(0);
  await expect(page.locator('input[name*="secret" i]')).toHaveCount(0);
  await expect(page.locator('input[placeholder*="secret" i]')).toHaveCount(0);
});

test('preview nav', async ({ page }) => {
  await goToPreviewGtm(page);

  const nav = page.locator('#admin-nav');
  const facebook = nav.getByRole('link', { name: 'Facebook Pixel', exact: true });
  const gtm = nav.getByRole('link', { name: 'Google Tag Manager', exact: true });
  await expect(facebook).toBeVisible();
  await expect(gtm).toBeVisible();

  const order = await nav.evaluate((el) => {
    const links = Array.from(el.querySelectorAll('a[href]'));
    return links.map((a) => ({ href: a.getAttribute('href') || '', text: (a.textContent || '').trim().replace(/\s+/g, ' ') }));
  });
  const fbIndex = order.findIndex((l) => l.href.includes('/admin/facebook.html'));
  const gtmIndex = order.findIndex((l) => l.href.includes('/admin/gtm.html'));
  expect(fbIndex).toBeGreaterThan(-1);
  expect(gtmIndex).toBe(fbIndex + 1);

  await expect(gtm).toHaveAttribute('aria-current', 'page');
  await expect(gtm).toHaveClass(/menu-active/);
});

test('preview save', async ({ page }) => {
  await goToPreviewGtm(page);

  const container = page.locator('#gtm-container-id');
  await expect(container).toHaveValue('GTM-XXXXXXX');

  await container.fill('foo');
  await page.getByRole('button', { name: 'Save settings', exact: true }).click();
  await expect(page.getByText('Use a Container ID like GTM-XXXXXXX, or leave it empty.')).toBeVisible();
  await expect(page.getByText('Settings saved.')).toHaveCount(0);

  await container.fill('GTM-ABCD123');
  await page.getByRole('button', { name: 'Save settings', exact: true }).click();
  await expect(page.getByText('Settings saved.')).toBeVisible();

  await page.reload();
  await dismissWelcome(page);
  await expect(page.locator('#gtm-container-id')).toHaveValue('GTM-ABCD123');
});

test('preview test', async ({ page }) => {
  await goToPreviewGtm(page);

  await page.getByRole('button', { name: 'Send test event', exact: true }).click();
  const result = page.getByText(/Transport:\s*server/);
  await expect(result).toBeVisible();
  await expect(page.getByText(/Status:\s*204/)).toBeVisible();
});

test('preview, nothing leaves the browser', async ({ page }) => {
  const calls = [];
  page.on('request', (request) => {
    if (request.url().includes('/api/admin/gtm/')) calls.push(request.url());
  });

  await goToPreviewGtm(page);

  // A) renders
  await expect(page.getByText('Sample Google Tag Manager data. Nothing is sent to Google in preview.')).toBeVisible();
  await expect(page.locator('#gtm-container-id')).toHaveValue('GTM-XXXXXXX');
  await expect(page.locator('#gtm-measurement-id')).toHaveValue('G-XXXXXXX');
  await expect(page.getByText('GTM_API_SECRET')).toBeVisible();

  // B) nav state
  const gtm = page.locator('#admin-nav').getByRole('link', { name: 'Google Tag Manager', exact: true });
  await expect(gtm).toHaveAttribute('aria-current', 'page');

  // C) save invalid then valid
  const container = page.locator('#gtm-container-id');
  await container.fill('foo');
  await page.getByRole('button', { name: 'Save settings', exact: true }).click();
  await expect(page.getByText('Use a Container ID like GTM-XXXXXXX, or leave it empty.')).toBeVisible();
  await container.fill('GTM-ABCD123');
  await page.getByRole('button', { name: 'Save settings', exact: true }).click();
  await expect(page.getByText('Settings saved.')).toBeVisible();

  // D) test event
  await page.getByRole('button', { name: 'Send test event', exact: true }).click();
  await expect(page.getByText(/Transport:\s*server/)).toBeVisible();
  await expect(page.getByText(/Status:\s*204/)).toBeVisible();

  expect(calls).toEqual([]);
});

test('mocked live API', async ({ page }) => {
  const gtmRequests = [];

  await page.route('**/api/admin/**', (route) => {
    const url = route.request().url();
    const method = route.request().method();

    if (url.includes('/api/admin/me')) {
      return route.fulfill({ json: { ok: true, email: 'live@example.com', must_change_password: false } });
    }
    if (url.includes('/api/admin/summary')) {
      return route.fulfill({ json: { ok: true, counts: { new: 1 }, todayNew: 1 } });
    }
    if (url.includes('/api/admin/gtm/settings') && method === 'GET') {
      return route.fulfill({
        json: { ok: true, container_id: 'GTM-LIVE123', server_url: '', measurement_id: 'G-LIVE12345', api_secret_set: true }
      });
    }
    if (url.includes('/api/admin/gtm/settings') && method === 'PUT') {
      gtmRequests.push({ method, url, body: route.request().postDataJSON() });
      const body = route.request().postDataJSON() || {};
      return route.fulfill({
        json: {
          ok: true,
          container_id: body.container_id || 'GTM-LIVE123',
          server_url: body.server_url || '',
          measurement_id: body.measurement_id || 'G-LIVE12345',
          api_secret_set: true
        }
      });
    }
    if (url.includes('/api/admin/gtm/test') && method === 'POST') {
      gtmRequests.push({ method, url });
      return route.fulfill({ json: { ok: true, transport: 'direct', status: 204 } });
    }
    return route.fulfill({ json: { ok: true } });
  });

  await page.goto('/admin/gtm.html');

  await expect(page.locator('#gtm-container-id')).toHaveValue('GTM-LIVE123');
  await expect(page.getByText('Sample Google Tag Manager data. Nothing is sent to Google in preview.')).toHaveCount(0);

  await page.getByRole('button', { name: 'Save settings', exact: true }).click();
  await expect.poll(() => gtmRequests.filter((r) => r.method === 'PUT' && r.url.includes('/api/admin/gtm/settings')).length).toBe(1);

  await page.getByRole('button', { name: 'Send test event', exact: true }).click();
  await expect.poll(() => gtmRequests.filter((r) => r.method === 'POST' && r.url.includes('/api/admin/gtm/test')).length).toBe(1);
});

test('mocked live 401', async ({ page }) => {
  await page.route('**/api/admin/**', (route) => {
    const url = route.request().url();
    if (url.includes('/api/admin/me')) {
      return route.fulfill({ status: 401, json: { ok: false, error: 'auth_required' } });
    }
    return route.fulfill({ status: 401, json: { ok: false, error: 'auth_required' } });
  });

  await page.goto('/admin/gtm.html');
  await page.waitForURL('**/admin/login.html');
  await expect(page).toHaveURL(/\/admin\/login\.html/);
});
