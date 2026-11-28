// SPDX-License-Identifier: AGPL-3.0-or-later
// @vitest-environment node
import { describe, expect, it, vi } from 'vitest';

vi.mock('@zephyrex/vtt-play', () => ({ DiceTray: () => null }));

const { rollLine } = await import('./RollSheet');

describe('rollLine', () => {
  it('a formula: who rolled it and the total', () => {
    expect(rollLine('Sister Venn', { formula: '2d10+3', total: 14 } as never)).toBe('Sister Venn rolls 2d10+3: 14.');
  });

  it('a test: success or failure, the roll against its target, and the degrees', () => {
    const test = { success: true, roll: 23, target: 41, degrees: 2, natural: null, steps: [] };
    expect(rollLine('Gus', test as never)).toBe('Gus succeeds: rolled 23 against 41, 2 degrees.');
    expect(rollLine('Gus', { ...test, success: false, roll: 100, degrees: 1, natural: 'failure' } as never)).toBe(
      'Gus fails: rolled 100 against 41, 1 degree, a natural 100.',
    );
  });
});

describe('a d20 test', () => {
  // The operator, 2026-11-26: "DnD doesn't have a degree's of success mechanic." / "There's also no natural 20
  // mechanic implemented for DnD." The VTT's d20 test reports degrees null and its natural 20 or 1 (VTT a1490af8).
  it('says no degrees, and names a natural 20 or 1', () => {
    const d20 = { success: false, roll: 11, target: 25, degrees: null, natural: null, mechanic: 'd20', natural_roll: null };
    expect(rollLine('Fennick', d20 as never)).toBe('Fennick fails: rolled 11 against 25.');
    expect(rollLine('Fennick', { ...d20, success: true, roll: 27, natural_roll: 20 } as never)).toBe(
      'Fennick succeeds: rolled 27 against 25, a natural 20.',
    );
    expect(rollLine('Fennick', { ...d20, roll: 4, natural_roll: 1 } as never)).toBe(
      'Fennick fails: rolled 4 against 25, a natural 1.',
    );
  });

  it("reads a d20 test by its total, the die beside it (build85's suite, 2026-11-28)", () => {
    const test = { roll: 14, total: 17, target: 15, success: true, degrees: null, natural_roll: null };
    expect(rollLine('Torvald', test as never)).toBe('Torvald succeeds: rolled 17 (14 on the die) against 15.');
  });
});
