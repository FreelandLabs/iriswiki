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
  await expect(page.locator('main').getByText('Rabbit', { exact: true })).toBeVisible();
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

for (const path of ['/', '/pack/test-pets/', '/a/rabbit/', '/grown-ups/', '/ask/', '/suggest/?a=rabbit']) {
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

async function solveGate(page: import('@playwright/test').Page) {
  const q = (await page.locator('.gate .q').textContent())!;
  const nums: Record<string, number> = {};
  const ones = ['zero','one','two','three','four','five','six','seven','eight','nine','ten','eleven','twelve','thirteen','fourteen','fifteen','sixteen','seventeen','eighteen','nineteen'];
  const tens = ['', '', 'twenty','thirty','forty','fifty','sixty','seventy','eighty','ninety'];
  ones.forEach((w, i) => (nums[w] = i));
  for (let t = 2; t < 10; t++) for (let o = 0; o < 10; o++) nums[o ? `${tens[t]}-${ones[o]}` : tens[t]] = t * 10 + o;
  for (let r = 0; r < 100; r++) nums[r ? `one hundred and ${Object.keys(nums).find((k) => nums[k] === r)}` : 'one hundred'] = 100 + r;
  const m = q.match(/What is (.+) (times|divided by) (.+)\?/)!;
  const a = nums[m[1]], b = nums[m[3]];
  const answer = m[2] === 'times' ? a * b : a / b;
  for (const d of String(answer)) await page.locator(`.keypad button[data-key="${d}"]`).click();
  await page.locator('.keypad button[data-key="ok"]').click();
}

test('topic requests need a grown-up and send only the topic words', async ({ page }) => {
  await page.goto('/ask/');
  await expect(page.locator('#ask-content')).toBeHidden();
  await solveGate(page);
  const input = page.getByLabel('What topic should Jasper add?');
  await input.fill('@someone https://example.com');
  await page.getByRole('button', { name: 'Send to Jasper' }).click();
  await expect(page.getByText(/Please use 2 to 60/)).toBeVisible();
  await input.fill('  Jerboas,  Gerbils & Kangaroos ');
  const req = page.waitForRequest('**/api/request');
  await page.getByRole('button', { name: 'Send to Jasper' }).click();
  expect((await req).postDataJSON()).toEqual({ topic: 'jerboas, gerbils & kangaroos' });
  await expect(page.getByText(/Thank you! Jasper got your idea/)).toBeVisible();
});

test('edit suggestions need a grown-up and send only the page, part and words', async ({ page }) => {
  await page.goto('/a/rabbit/');
  await page.getByRole('link', { name: 'Grown-ups: suggest a change to this page' }).click();
  await expect(page).toHaveURL(/\/suggest\/\?a=rabbit/);
  await expect(page.locator('#suggest-content')).toBeHidden();
  await solveGate(page);
  await expect(page.locator('[data-suggest-title]')).not.toHaveText('…');
  const box = page.getByLabel("What should it say, or what's wrong?");
  await box.fill('see https://example.com please');
  await page.getByRole('button', { name: 'Send to Jasper' }).click();
  await expect(page.getByText(/leave out links/)).toBeVisible();
  await page.getByLabel('Hard to understand').check();
  await box.fill('The second sentence uses a word my child did not know.');
  await page.route('**/api/suggest', (route) => route.fulfill({ status: 204 }));
  const req = page.waitForRequest('**/api/suggest');
  await page.getByRole('button', { name: 'Send to Jasper' }).click();
  const sent = (await req).postDataJSON();
  expect(Object.keys(sent).sort()).toEqual(['kind', 'part', 'rev', 'slug', 'text']);
  expect(sent).toMatchObject({ slug: 'rabbit', kind: 'hard', part: 'The whole page' });
  await expect(page.getByText(/Thank you! Jasper got your suggestion/)).toBeVisible();
});

test('a search with no results offers to ask for the topic', async ({ page }) => {
  await page.goto('/');
  const ask = page.getByRole('link', { name: 'Ask Jasper to add this topic' });
  await expect(ask).toBeHidden();
  await page.locator('#iris-search').fill('volcanoes');
  await expect(ask).toBeVisible({ timeout: 10_000 });
  await ask.click();
  await solveGate(page);
  await expect(page.getByLabel('What topic should Jasper add?')).toHaveValue('volcanoes');
});

test('sidebar links to popular and new articles, skipping anything unpublished', async ({ page }) => {
  await page.goto('/');
  const side = page.getByRole('complementary', { name: 'More to read' });
  const popular = side.locator('[data-popular]');
  await expect(popular).toBeVisible();
  await expect(popular.locator('a')).toHaveText(['Rabbit', 'Guinea pig']);
  await expect(popular.locator('a').first()).toHaveAttribute('href', '/a/rabbit/');
  await expect(side.getByRole('heading', { name: 'New in the library' })).toBeVisible();
  await expect(side.getByRole('link', { name: 'Hamster' })).toHaveCount(0);
  await side.getByRole('link', { name: 'Guinea pig' }).last().click();
  await expect(page).toHaveURL(/\/a\/guinea-pig\/$/);
});

test('reading an article counts one anonymous view', async ({ page }) => {
  const views: unknown[] = [];
  page.on('request', (r) => { if (r.url().endsWith('/api/view')) views.push(r.postDataJSON()); });
  await page.goto('/a/rabbit/');
  await expect.poll(() => views.length).toBe(1);
  expect(views[0]).toEqual({ slug: 'rabbit' });
  await page.reload();
  await page.waitForTimeout(500);
  expect(views.length).toBe(1);
});


test('home shows a real fact straight away, and Jasper picks a new move each time', async ({ page }) => {
  await page.goto('/');
  await expect(page.locator('#fact a')).toHaveAttribute('href', /^\/a\//);
  const jasper = page.locator('svg.jasper-play');
  const moves = new Set<string>();
  let last = '';
  for (let i = 0; i < 6; i++) {
    await jasper.click();
    const move = (await jasper.getAttribute('data-move'))!;
    expect(move).not.toBe(last);
    last = move;
    moves.add(move);
  }
  expect(moves.size).toBeGreaterThan(1);
});
