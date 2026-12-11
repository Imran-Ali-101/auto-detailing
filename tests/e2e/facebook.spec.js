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

function visiblePanel(page) {
  return page.locator('[role="tabpanel"]:visible');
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

test('preview, all five tabs', async ({ page }) => {
  await enterPreview(page);
  await page.goto('/admin/facebook.html');
  await dismissWelcome(page);

  const alert = page.getByText('Sample Facebook data. Nothing is sent to Meta in preview.');
  await expect(alert).toBeVisible();

  // Overview
  await page.getByRole('tab', { name: 'Overview', exact: true }).click();
  const overview = visiblePanel(page);
  await expect(overview.getByRole('heading', { name: 'Connection', exact: true })).toBeVisible();
  await expect(overview.getByText('Pixel ID', { exact: true }).first()).toBeVisible();
  await expect(overview.getByText('Access token', { exact: true }).first()).toBeVisible();
  await expect(overview.getByText('Mode', { exact: true }).first()).toBeVisible();
  await expect(overview.getByText('Sent', { exact: true }).first()).toBeVisible();
  await expect(overview.getByText('Failed', { exact: true }).first()).toBeVisible();
  await expect(overview.getByText('Skipped', { exact: true }).first()).toBeVisible();
  await expect(overview.getByText('Not sent', { exact: true }).first()).toBeVisible();

  // What Meta needs
  await page.getByRole('tab', { name: 'What Meta needs', exact: true }).click();
  const needs = visiblePanel(page);
  const paramIds = ['em', 'ph', 'fn', 'ln', 'ct', 'st', 'zp', 'country', 'external_id', 'client_ip_address', 'client_user_agent', 'fbp', 'fbc'];
  for (const id of paramIds) {
    await expect(needs.getByText(id, { exact: true }).first()).toBeVisible();
  }
  await expect(needs.getByRole('heading', { name: 'Cleaning pipeline: one sample customer', exact: true })).toBeVisible();

  // Customers
  await page.getByRole('tab', { name: 'Customers', exact: true }).click();
  const customers = visiblePanel(page);
  await expect(customers.getByText('Maria Gonzalez').first()).toBeVisible();
  await expect(customers.getByText('Manual', { exact: true }).first()).toBeVisible();
  await expect(customers.getByText('Auto-send', { exact: true }).first()).toBeVisible();

  // Events log
  await page.getByRole('tab', { name: 'Events log', exact: true }).click();
  const events = visiblePanel(page);
  await expect(events.getByText('Lead').first()).toBeVisible();

  // Setup
  await page.getByRole('tab', { name: 'Setup', exact: true }).click();
  const setup = visiblePanel(page);
  await expect(setup.locator('#fb-pixel-id')).toHaveValue('123456789012345');
  await expect(setup.getByText('META_CAPI_TOKEN:')).toBeVisible();
  await expect(setup.getByText(/^(Set|Not set)$/).first()).toBeVisible();
  const checklistItems = setup.locator('ul.divide-y > li');
  await expect(checklistItems).toHaveCount(7);
});

test('preview, nothing leaves the browser', async ({ page }) => {
  await enterPreview(page);

  const calls = [];
  page.on('request', (request) => {
    if (request.url().includes('/api/admin/facebook/')) calls.push(request.url());
  });

  await page.goto('/admin/facebook.html');
  await dismissWelcome(page);
  await expect(page.getByRole('tab', { name: 'Overview', exact: true })).toBeVisible();

  const tabs = ['Overview', 'What Meta needs', 'Customers', 'Events log', 'Setup'];
  for (const name of tabs) {
    await page.getByRole('tab', { name, exact: true }).click();
    await expect(page.locator('[role="tabpanel"]:visible')).toBeVisible();
  }

  expect(calls).toEqual([]);
});

test('preview, send flow', async ({ page }) => {
  await enterPreview(page);
  await page.goto('/admin/facebook.html');
  await dismissWelcome(page);

  await page.getByRole('tab', { name: 'Customers', exact: true }).click();
  const customers = visiblePanel(page);
  await expect(customers.getByText('Maria Gonzalez').first()).toBeVisible();

  const sendBtn = customers.getByRole('button', { name: 'Send', exact: true }).and(page.locator(':not([disabled])')).first();
  await expect(sendBtn).toBeVisible();
  await sendBtn.click();

  await expect(page.getByText('Simulated in preview. Nothing was sent to Meta.')).toBeVisible();

  await page.getByRole('tab', { name: 'Events log', exact: true }).click();
  const events = visiblePanel(page);
  await expect(events.getByText('Simulated').first()).toBeVisible();
});

test('preview, payload modal', async ({ page }) => {
  await enterPreview(page);
  await page.goto('/admin/facebook.html');
  await dismissWelcome(page);

  await page.getByRole('tab', { name: 'Customers', exact: true }).click();
  const customers = visiblePanel(page);
  await expect(customers.getByText('Maria Gonzalez').first()).toBeVisible();

  const previewBtn = customers.getByRole('button', { name: 'Preview payload', exact: true }).and(page.locator(':not([disabled])')).first();
  await expect(previewBtn).toBeVisible();
  await previewBtn.click();

  const dialog = page.locator('#facebook-payload-dialog[open]');
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText('Preview payload', { exact: true }).first()).toBeVisible();

  const payload = dialog.locator('pre');
  await expect(payload).toBeVisible();
  await expect.poll(async () => (await payload.textContent()) || '').toContain('"event_name"');
});

test('mocked live API', async ({ page }) => {
  const overviewCalls = [];

  const customer = {
    booking_id: 9001,
    tracking_code: 'GS-TEST-0001',
    name: 'Test Customer',
    email: 'test.customer@example.com',
    phone: '+1 (813) 555-0001',
    city: 'Tampa',
    state: 'FL',
    zip: '33602',
    country: 'US',
    created_at: '2026-12-01T10:00:00Z',
    marketing_consent: true,
    consent_at: '2026-12-01T10:00:00Z',
    fb_status: 'sent',
    fb_sent_at: '2026-12-01T11:00:00Z',
    fb_last_error: null,
    data_quality: 90,
    has_event_id: true,
    too_old: false
  };

  const event = {
    id: 'ev-1',
    ts: '2026-12-01T10:00:00Z',
    booking_id: 9001,
    event_name: 'Lead',
    event_id: 'evt-abc-123',
    source: 'server',
    status: 'sent',
    response: { events_received: 1, fbtrace_id: 'trace-1' },
    error: null
  };

  await page.route('**/api/admin/**', (route) => {
    const url = route.request().url();
    if (url.includes('/api/admin/facebook/overview')) {
      overviewCalls.push(url);
      return route.fulfill({
        json: {
          ok: true,
          pixel_id: '111222333444555',
          token_set: true,
          mode: 'manual',
          counts: { sent: 2, failed: 1, skipped: 0, not_sent: 3 },
          last_event: { ts: '2026-12-01T10:00:00Z', event_name: 'Lead', status: 'sent', event_id: 'abc' }
        }
      });
    }
    if (url.includes('/api/admin/me')) {
      return route.fulfill({ json: { ok: true, email: 'live@example.com', must_change_password: false } });
    }
    if (url.includes('/api/admin/summary')) {
      return route.fulfill({ json: { ok: true, counts: { new: 1 }, todayNew: 1 } });
    }
    if (url.includes('/api/admin/facebook/settings')) {
      return route.fulfill({
        json: { ok: true, pixel_id: '111222333444555', mode: 'manual', test_event_code: '', token_set: true }
      });
    }
    if (url.includes('/api/admin/facebook/customers')) {
      return route.fulfill({ json: { ok: true, items: [customer], page: 1, perPage: 20, hasMore: false } });
    }
    if (url.includes('/api/admin/facebook/events')) {
      return route.fulfill({ json: { ok: true, items: [event], page: 1, perPage: 20, hasMore: false } });
    }
    if (url.includes('/api/admin/facebook/checklist')) {
      return route.fulfill({ json: { ok: true, steps: [{ id: 'pixel_created', done: true, note: '' }] } });
    }
    return route.fulfill({ json: { ok: true } });
  });

  await page.goto('/admin/facebook.html');

  await expect(page.getByText('111222333444555').first()).toBeVisible();
  await expect(page.getByText('Sample Facebook data. Nothing is sent to Meta in preview.')).toBeHidden();
  await expect.poll(() => overviewCalls.length).toBeGreaterThan(0);
});

test('mocked live 401', async ({ page }) => {
  await page.route('**/api/admin/**', (route) => {
    const url = route.request().url();
    if (url.includes('/api/admin/me')) {
      return route.fulfill({ status: 401, json: { ok: false } });
    }
    return route.fulfill({ status: 401, json: { ok: false } });
  });

  await page.goto('/admin/facebook.html');
  await page.waitForURL('**/admin/login.html');
});
