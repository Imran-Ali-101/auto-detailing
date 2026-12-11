import { expect, test } from '@playwright/test';

const CONSENT_KEY = 'gs_consent';
const VID_KEY = 'gs_analytics_vid';
const SESSION_KEY = 'gs_analytics_session';
// crypto.randomUUID() when available, analytics.js's `gs-...` fallback otherwise.
const VISITOR_ID_PATTERN = /^(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|gs-[0-9a-z]+(?:-[0-9a-z]+)+)$/i;

function parseRequestBody(request) {
  // sendBeacon posts a Blob, so postData() can be null; fall back to the raw buffer.
  const text = request.postData() ?? request.postDataBuffer()?.toString('utf8') ?? '';
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

// Stub /api/t so no request reaches the real server, and record each parsed
// body (in request order) for counting and assertions.
async function stubAnalytics(page) {
  const hits = [];
  await page.route('**/api/t', async (route) => {
    hits.push(parseRequestBody(route.request()));
    await route.fulfill({ status: 204 });
  });
  return hits;
}

async function clearAnalyticsStorage(page) {
  await page.evaluate((keys) => {
    for (const key of keys) {
      try {
        window.localStorage.removeItem(key);
      } catch {
        /* storage unavailable */
      }
    }
  }, [CONSENT_KEY, VID_KEY, SESSION_KEY]);
}

// Clearing on about:blank would not touch this origin's storage, so visit the
// page, clear, then reload: the reload is the clean load under test. Any hit
// from the priming navigation is discarded so counts start at zero.
async function loadWithClearedStorage(page, hits, path = '/index.html') {
  await page.goto(path);
  await clearAnalyticsStorage(page);
  hits.length = 0;
  await page.reload();
}

function readStorage(page, key) {
  return page.evaluate((k) => window.localStorage.getItem(k), key);
}

test('no consent yet: banner visible and no /api/t request until accept sends one pageview', async ({ page }) => {
  const hits = await stubAnalytics(page);
  await loadWithClearedStorage(page, hits);

  await expect(page.locator('[data-consent-banner]')).toBeVisible();
  expect(hits).toHaveLength(0);

  await page.locator('[data-consent-accept]').click();
  await expect(page.locator('[data-consent-banner]')).toBeHidden();

  expect(await readStorage(page, CONSENT_KEY)).toBe('granted');

  const vid = await readStorage(page, VID_KEY);
  expect(vid).toMatch(VISITOR_ID_PATTERN);

  await expect.poll(() => hits.length).toBe(1);
  const pageview = hits[0];
  expect(pageview).not.toBeNull();
  expect(pageview.event).toBe('pageview');
  expect(pageview.visitor_id).toBe(vid);
  expect(pageview.session_id).toBeTruthy();
  expect(pageview.consent).toBe('granted');
  expect(pageview.extra?.phone).toBeUndefined();
  expect(pageview.extra?.url).toBeUndefined();

  await page.reload();
  await expect(page.locator('[data-consent-banner]')).toBeHidden();
  await expect.poll(() => hits.length).toBe(2);
  expect(hits[1]).not.toBeNull();
  expect(hits[1].event).toBe('pageview');
});

test('decline: banner hides, no visitor id, zero /api/t requests, and stays denied after reload', async ({ page }) => {
  const hits = await stubAnalytics(page);
  await loadWithClearedStorage(page, hits);

  await expect(page.locator('[data-consent-banner]')).toBeVisible();
  expect(hits).toHaveLength(0);

  await page.locator('[data-consent-decline]').click();
  await expect(page.locator('[data-consent-banner]')).toBeHidden();

  expect(await readStorage(page, CONSENT_KEY)).toBe('denied');
  expect(await readStorage(page, VID_KEY)).toBeNull();
  expect(hits).toHaveLength(0);

  await page.reload();
  await expect(page.locator('[data-consent-banner]')).toBeHidden();
  expect(hits).toHaveLength(0);
});

test('GPC: treated as decline on load and privacy choices reveals the GPC banner without accept', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'globalPrivacyControl', { value: true, configurable: true });
  });
  const hits = await stubAnalytics(page);
  await loadWithClearedStorage(page, hits);

  await expect(page.locator('[data-consent-banner]')).toBeHidden();
  expect(await readStorage(page, CONSENT_KEY)).toBe('denied');
  expect(hits).toHaveLength(0);

  await page.locator('[data-privacy-choices]').first().click();

  await expect(page.locator('[data-consent-banner]')).toBeVisible();
  await expect(page.locator('[data-consent-gpc-note]')).toBeVisible();
  await expect(page.locator('[data-consent-accept]')).toBeHidden();
  await expect(page.locator('[data-consent-decline]')).toBeVisible();
  expect(hits).toHaveLength(0);
});

test('post-consent custom events: site:quote-result sends quote_result with visitor and session ids', async ({ page }) => {
  await page.addInitScript(() => {
    try {
      window.localStorage.setItem('gs_consent', 'granted');
    } catch {
      /* storage unavailable */
    }
  });
  const hits = await stubAnalytics(page);
  await page.goto('/index.html');

  await expect(page.locator('[data-consent-banner]')).toBeHidden();
  // Wait until listeners are bound (initial pageview has been sent).
  await expect.poll(() => hits.length).toBe(1);
  expect(hits[0]?.event).toBe('pageview');

  const quoteResultRequest = page.waitForRequest((request) =>
    request.url().includes('/api/t') && request.method() === 'POST');
  await page.evaluate(() => {
    document.dispatchEvent(new CustomEvent('site:quote-result', {
      detail: { vehicle: 'sedan', service: 'wash' }
    }));
  });

  const body = parseRequestBody(await quoteResultRequest);
  expect(body).not.toBeNull();
  expect(body.event).toBe('quote_result');
  expect(body.visitor_id).toBeTruthy();
  expect(body.session_id).toBeTruthy();
  expect(body.extra?.vehicle).toBe('sedan');
  expect(body.extra?.service).toBe('wash');
});

test('privacy page: heading renders and privacy choices shows the consent banner', async ({ page }) => {
  // Pre-deny so the banner starts hidden and the click is what reveals it.
  await page.addInitScript(() => {
    try {
      window.localStorage.setItem('gs_consent', 'denied');
    } catch {
      /* storage unavailable */
    }
  });
  await stubAnalytics(page);
  await page.goto('/privacy.html');

  const heading = page.locator('h1');
  await expect(heading).toBeVisible();
  await expect(heading).toHaveText('Privacy');
  await expect(page.locator('[data-consent-banner]')).toBeHidden();

  // The privacy page has two [data-privacy-choices] controls (body + footer).
  await page.locator('[data-privacy-choices]').first().click();
  await expect(page.locator('[data-consent-banner]')).toBeVisible();
});
