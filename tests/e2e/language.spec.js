import { expect, test } from '@playwright/test';

async function chooseSpanish(page) {
  const toggle = page.locator('.lang-btn[lang="es"], .admin-lang-btn[lang="es"]').first();
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('html')).toHaveAttribute('lang', 'es');
}

test('choosing ES survives a reload and a move to another page', async ({ page }) => {
  await page.goto('/index.html');

  await chooseSpanish(page);
  expect(await page.evaluate(() => window.localStorage.getItem('lang'))).toBe('es');

  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('lang', 'es');
  await expect(page.locator('.lang-btn[lang="es"]').first()).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.site-header .nav-list a').first()).toHaveText('Servicios');

  await page.goto('/services.html');
  await expect(page.locator('html')).toHaveAttribute('lang', 'es');
  await expect(page.locator('.lang-btn[lang="es"]').first()).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.site-header .nav-list a').first()).toHaveText('Servicios');
});

test('?lang=es is honoured and becomes the saved choice', async ({ page }) => {
  await page.goto('/contact.html?lang=es');

  await expect(page.locator('html')).toHaveAttribute('lang', 'es');
  await expect(page.locator('.lang-btn[lang="es"]').first()).toHaveAttribute('aria-pressed', 'true');
  expect(await page.evaluate(() => window.localStorage.getItem('lang'))).toBe('es');

  await page.goto('/index.html');
  await expect(page.locator('html')).toHaveAttribute('lang', 'es');
});

test('the admin shares the same saved language', async ({ page }) => {
  await page.goto('/index.html');
  await chooseSpanish(page);

  await page.goto('/admin/login.html');
  await expect(page.locator('html')).toHaveAttribute('lang', 'es');
  await expect(page.locator('.admin-lang-btn[lang="es"]')).toHaveAttribute('aria-pressed', 'true');

  await page.locator('.admin-lang-btn[lang="en"]').click();
  await expect(page.locator('.admin-lang-btn[lang="en"]')).toHaveAttribute('aria-pressed', 'true');

  await page.goto('/index.html');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.locator('.lang-btn[lang="en"]').first()).toHaveAttribute('aria-pressed', 'true');
});
