// SPDX-License-Identifier: AGPL-3.0-or-later
// @vitest-environment node
import { afterEach, describe, expect, it, vi } from 'vitest';

vi.mock('@zephyrex/auth/lib/session', () => ({ csrfHeaders: () => ({}) }));

const { checkInspiration, inspirationOf, spendInspiration } = await import('./inspiration');

// Inspiration for excellent in-canon roleplay (the operator, 2026-11-30); the VTT's Heroic Inspiration.
describe('inspiration', () => {
  afterEach(() => vi.unstubAllGlobals());
  const answered = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });

  it("reads the VTT's state, and none where the system has it not", () => {
    expect(inspirationOf({ name: 'Heroic Inspiration', held: true, can_spend: true })).toEqual({
      name: 'Heroic Inspiration',
      held: true,
      canSpend: true,
    });
    expect(inspirationOf(null)).toBeNull();
  });

  it('is the held state when granted, and null when the line was ordinary play', async () => {
    const fetched = vi.fn(async (_url: string, _init?: RequestInit) =>
      answered({ inspiration_check: { granted: true, inspiration: { name: 'Heroic Inspiration', held: true } } }),
    );
    vi.stubGlobal('fetch', fetched);
    expect(await checkInspiration('c1', 'm1', 'p1')).toMatchObject({ name: 'Heroic Inspiration', held: true });
    expect(JSON.parse(String(fetched.mock.calls[0]?.[1]?.body))).toEqual({
      inspiration_check: { chat_id: 'c1', leaf_id: 'm1', character_id: 'p1' },
    });
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => answered({ inspiration_check: { granted: false, reason: 'ordinary play' } })),
    );
    expect(await checkInspiration('c1', 'm1', 'p1')).toBeNull();
  });

  it('spends it on the latest test, and is null when the VTT refuses', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => answered({ spend_inspiration: { test: { roll: 18, total: 21, target: 15, success: true } } })),
    );
    expect(await spendInspiration('p1', 't1')).toMatchObject({ success: true, total: 21 });
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('{}', { status: 422 })),
    );
    expect(await spendInspiration('p1', 't1')).toBeNull();
  });
});
