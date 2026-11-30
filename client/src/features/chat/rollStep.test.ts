// SPDX-License-Identifier: AGPL-3.0-or-later
// @vitest-environment node
import { describe, expect, it, vi } from 'vitest';

vi.mock('@zephyrex/auth/lib/session', () => ({ csrfHeaders: () => ({}) }));

const { decideRoll, makeRoll, testLine } = await import('./rollStep');

describe('testLine', () => {
  it("reads a d20 test by its total, the die beside it (build85's suite, 2026-11-28)", () => {
    const answer = { roll: 14, total: 17, target: 15, success: true, natural_roll: null };
    expect(testLine('Torvald Greyhelm', 'Strength (medium)', answer)).toBe(
      'Torvald Greyhelm: Strength (medium). Rolled 17 (14 on the die) against 15: succeeds.',
    );
  });

  it("keeps a d20's natural 20", () => {
    const answer = { roll: 20, total: 23, target: 15, success: true, natural_roll: 20 };
    expect(testLine('Ilsa', 'Perception', answer)).toBe(
      'Ilsa: Perception. Rolled 23 (20 on the die) against 15: succeeds, a natural 20.',
    );
  });

  it('reads a percentile test by its roll, with its degrees', () => {
    const answer = { roll: 23, target: 45, success: true, degrees: 2, total: null };
    expect(testLine('Gus', 'Awareness', answer)).toBe('Gus: Awareness. Rolled 23 against 45: succeeds, 2 degrees.');
  });
});

// The GM's discretion (the operator, 2026-11-30): the server's call goes to the VTT's test, and says so in the line.
describe('advantage', () => {
  const answered = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });

  it('reads the edge from needs_roll and rolls the test with it', async () => {
    const sent: unknown[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        sent.push(JSON.parse(String(init?.body)));
        return url.includes('needs_roll')
          ? answered({
              needs_roll: {
                decided: true,
                kind: 'test',
                name: 'stealth',
                label: 'Stealth (medium)',
                advantage: 'advantage',
              },
            })
          : answered({ test: { roll: 17, total: 20, target: 15, success: true, natural_roll: null } });
      }),
    );
    const roll = await decideRoll('c1', 'm1', 'p1');
    expect(roll).toMatchObject({ kind: 'test', advantage: 'advantage' });
    if (roll === null) return;
    expect(await makeRoll(roll, 'Wren')).toBe(
      'Wren: Stealth (medium), with advantage. Rolled 20 (17 on the die) against 15: succeeds.',
    );
    expect(sent.at(-1)).toMatchObject({ test: { name: 'stealth', advantage: 'advantage' } });
    vi.unstubAllGlobals();
  });

  it('rolls plain where the system has no advantage (the VTT refuses it)', async () => {
    const sent: unknown[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_url: string, init?: RequestInit) => {
        const body = JSON.parse(String(init?.body)) as { test: Record<string, unknown> };
        sent.push(body);
        return 'advantage' in body.test
          ? new Response('{}', { status: 422 })
          : answered({ test: { roll: 30, target: 45, success: true, degrees: 1 } });
      }),
    );
    const line = await makeRoll(
      { kind: 'test', personId: 'p1', name: 'awareness', difficulty: null, label: 'Awareness', advantage: 'disadvantage' },
      'Gus',
    );
    expect(line).toBe('Gus: Awareness. Rolled 30 against 45: succeeds, 1 degree.');
    expect(sent).toHaveLength(2);
    vi.unstubAllGlobals();
  });
});
