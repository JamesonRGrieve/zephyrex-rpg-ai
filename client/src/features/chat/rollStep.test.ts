// SPDX-License-Identifier: AGPL-3.0-or-later
// @vitest-environment node
import { describe, expect, it, vi } from 'vitest';

vi.mock('@zephyrex/auth/lib/session', () => ({ csrfHeaders: () => ({}) }));

const { testLine } = await import('./rollStep');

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
