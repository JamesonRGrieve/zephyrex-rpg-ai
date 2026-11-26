// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Every screen, photographed for review (the operator, 2026-11-26: "Are your end to end tests producing screenshots
 * of every screen that you're inspecting for UI/UX issues? The right hand menu is very text-heavy"). As the test
 * user on a live instance (PROD_SESSION, LIVE_ORIGIN): each page the left-hand nav reaches, then the latest chat's
 * play screen, its right-hand panel with each section opened in turn, and its map. Desktop and phone widths. The
 * pictures land in the test's output (screens/<width>-<name>.png) for review; nothing is asserted beyond each page
 * answering.
 */
import { randomBytes } from 'node:crypto';
import { type Page, expect, test } from '@playwright/test';

const ORIGIN = process.env.LIVE_ORIGIN ?? 'https://rpg.jamesonrgrieve.ca';
const HOST = new URL(ORIGIN).hostname;
const SESSION = process.env.PROD_SESSION ?? '';

const WIDTHS = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'phone', width: 390, height: 844 },
];

async function signIn(page: Page): Promise<void> {
  await page.context().addCookies([
    { name: 'zx_session', value: SESSION, domain: HOST, path: '/', secure: true, httpOnly: true, sameSite: 'Lax' },
    {
      name: 'zx_csrf',
      value: randomBytes(24).toString('base64url'),
      domain: HOST,
      path: '/',
      secure: true,
      httpOnly: false,
      sameSite: 'Lax',
    },
  ]);
}

const slug = (text: string) =>
  text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 60) || 'page';

for (const size of WIDTHS) {
  test(`every screen at ${size.name} width`, async ({ page }, testInfo) => {
    test.skip(SESSION === '', 'PROD_SESSION (the test user) is required');
    await page.setViewportSize({ width: size.width, height: size.height });
    await signIn(page);
    const shot = async (name: string) =>
      page.screenshot({ path: testInfo.outputPath(`screens/${size.name}-${name}.png`), fullPage: true });

    await page.goto('/');
    await page.waitForLoadState('networkidle').catch(() => undefined);
    await shot('00-home');

    // Every page the left-hand nav reaches (its sub pages included), once each.
    const nav = page.getByRole('navigation').first();
    const opened = new Set<string>();
    const hrefs = await nav
      .locator('a[href^="/"]')
      .evaluateAll((links) => links.map((one) => [one.getAttribute('href') ?? '', (one.textContent ?? '').trim()]));
    let index = 1;
    for (const [href, label] of hrefs) {
      if (href === '' || opened.has(href)) continue;
      opened.add(href);
      const answer = await page.goto(href);
      expect(answer?.status() ?? 200, `${href} answers`).toBeLessThan(500);
      await page.waitForLoadState('networkidle').catch(() => undefined);
      await shot(`${String(index).padStart(2, '0')}-${slug(label || href)}`);
      index += 1;
    }

    // The latest chat's play screen, its right-hand panel section by section, and its map.
    const chats = await page.evaluate(async () => {
      const response = await fetch('/api/v1/chat?limit=50');
      return ((await response.json()) as { chats?: { id: string; updated_at?: string; campaign_id?: string | null }[] })
        .chats;
    });
    const latest = [...(chats ?? [])]
      .filter((one) => one.campaign_id)
      // Never one being played right now (the scenario suite may be in it): untouched for a quarter of an hour.
      .filter((one) => Date.now() - Date.parse(`${String(one.updated_at).replace(/Z?$/, 'Z')}`) > 15 * 60_000)
      .sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)))[0];
    if (latest === undefined) return;
    await page.goto(`/play/${latest.id}`);
    await page.waitForLoadState('networkidle').catch(() => undefined);
    await shot('50-play');
    const sections = page.locator('[data-state] button[aria-expanded]');
    const count = await sections.count();
    for (let at = 0; at < count; at += 1) {
      const trigger = sections.nth(at);
      const label = ((await trigger.textContent()) ?? `section-${at}`).trim();
      if ((await trigger.getAttribute('aria-expanded')) !== 'true') await trigger.click().catch(() => undefined);
      await page.waitForTimeout(800);
      await shot(`51-panel-${String(at).padStart(2, '0')}-${slug(label)}`);
    }
    const map = page.getByRole('tab', { name: /map/i }).or(page.getByRole('button', { name: /^map$/i })).first();
    if (await map.isVisible().catch(() => false)) {
      await map.click();
      await page.waitForTimeout(2000);
      await shot('60-map');
    }
  });
}
