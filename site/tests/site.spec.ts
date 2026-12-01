import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

test('home shows Jasper and published topics only', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: "Hi! I'm Jasper." })).toBeVisible();
  await expect(page.getByRole('link', { name: /Test pets/ })).toBeVisible();
  await expect(page.getByText('New!')).toHaveCount(0); // published_on is in the future in the fixture
});

test('pending articles never appear', async ({ page }) => {
  await page.goto('/pack/test-pets/');
  await expect(page.getByText('Rabbit', { exact: true })).toBeVisible();
  await expect(page.getByText(/PENDING ARTICLE/)).toHaveCount(0);
  const res = await page.goto('/a/hamster/');
  expect(res?.status()).toBe(404);
});

test('article links stay inside the site and glossary works', async ({ page }) => {
  await page.goto('/a/rabbit/');
  await expect(page.getByRole('heading', { level: 1, name: 'Rabbit' })).toBeVisible();
  // Mammal is not published, so it is plain text; Guinea pig is published, so it links.
  await expect(page.locator('article a')).toHaveCount(1);
  await expect(page.locator('article a')).toHaveAttribute('href', '/a/guinea-pig/');
  const hrefs = await page.locator('a[href]').evaluateAll((as) => as.map((a) => a.getAttribute('href')!));
  for (const h of hrefs) expect(h.startsWith('/') || h.startsWith('#')).toBeTruthy();
  await page.getByRole('button', { name: 'herbivores' }).click();
  await expect(page.locator('.gloss-pop')).toContainText('Animals that eat only plants.');
});

test('report button sends only fixed reasons', async ({ page }) => {
  await page.goto('/a/rabbit/');
  const req = page.waitForRequest('**/api/report');
  await page.getByRole('button', { name: 'Confusing' }).click();
  const body = (await req).postDataJSON();
  expect(Object.keys(body).sort()).toEqual(['reason', 'rev', 'slug']);
  await expect(page.getByText('Thank you!')).toBeVisible();
});

test('grown-up gate hides content until answered', async ({ page }) => {
  await page.goto('/grown-ups/');
  await expect(page.locator('#grownup-content')).toBeHidden();
  const q = (await page.locator('.gate .q').textContent())!;
  const nums: Record<string, number> = {};
  const ones = ['zero','one','two','three','four','five','six','seven','eight','nine','ten','eleven','twelve','thirteen','fourteen','fifteen','sixteen','seventeen','eighteen','nineteen'];
  const tens = ['', '', 'twenty','thirty','forty','fifty','sixty','seventy','eighty','ninety'];
  ones.forEach((w, i) => (nums[w] = i));
  for (let t = 2; t < 10; t++) for (let o = 0; o < 10; o++) nums[o ? `${tens[t]}-${ones[o]}` : tens[t]] = t * 10 + o;
  for (let h = 1; h < 2; h++) for (let r = 0; r < 100; r++) nums[r ? `one hundred and ${Object.keys(nums).find((k) => nums[k] === r)}` : 'one hundred'] = 100 + r;
  const m = q.match(/What is (.+) (times|divided by) (.+)\?/)!;
  const a = nums[m[1]], b = nums[m[3]];
  const answer = m[2] === 'times' ? a * b : a / b;
  for (const d of String(answer)) await page.locator(`.keypad button[data-key="${d}"]`).click();
  await page.locator('.keypad button[data-key="ok"]').click();
  await expect(page.locator('#grownup-content')).toBeVisible();
});

for (const path of ['/', '/pack/test-pets/', '/a/rabbit/', '/grown-ups/']) {
  test(`no serious accessibility problems on ${path}`, async ({ page }) => {
    await page.goto(path);
    const results = await new AxeBuilder({ page }).disableRules(['region']).analyze();
    const serious = results.violations.filter((v) => ['serious', 'critical'].includes(v.impact || ''));
    expect(serious.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
}

test('search finds approved articles under the strict CSP', async ({ page }) => {
  const errors: string[] = [];
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  await page.goto('/');
  await page.getByLabel('Search Jasper’s library').fill('herbivores');
  await expect(page.locator('.pagefind-ui__result-link').first()).toHaveText('Rabbit', { timeout: 10_000 });
  expect(errors.filter((e) => /Content Security Policy/i.test(e))).toEqual([]);
});

test('the "being checked" notice stays hidden unless the page was reported', async ({ page }) => {
  await page.goto('/a/rabbit/');
  await expect(page.locator('[data-checking]')).toBeHidden();
  await expect(page.locator('article')).toBeVisible();
});

test('donation link appears only behind the grown-up gate', async ({ page }) => {
  for (const path of ['/', '/pack/test-pets/', '/a/rabbit/']) {
    await page.goto(path);
    await expect(page.locator('a[href*="ko-fi.com"]')).toHaveCount(0);
  }
  await page.goto('/grown-ups/');
  const link = page.locator('a[href="https://ko-fi.com/example"]');
  await expect(link).toBeHidden();
  await expect(link).toHaveAttribute('rel', 'noopener noreferrer');
});
