// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { readLevels } from './StartingLevel';

// The operator, 2026-11-25: a one-shot's starting level is "supposed to be selectable 1-4, not constant 4".
describe('readLevels', () => {
  it('offers 1 to the campaign’s own cap, held within the pack’s maximum', () => {
    expect(readLevels({ max_level: 20, starting_level_max: 4, starting_level: 3 })).toEqual({ maxLevel: 4, startingLevel: 3 });
    expect(readLevels({ max_level: 3, starting_level_max: 4, starting_level: 2 })).toEqual({ maxLevel: 3, startingLevel: 2 });
  });

  it('offers the pack’s range with no cap, as an older VTT answers', () => {
    expect(readLevels({ max_level: 20, starting_level: 4 })).toEqual({ maxLevel: 20, startingLevel: 4 });
  });

  it('keeps the chosen level within the cap, and reads no pack as nothing', () => {
    expect(readLevels({ max_level: 20, starting_level_max: 4, starting_level: 9 })).toEqual({ maxLevel: 4, startingLevel: 4 });
    expect(readLevels({})).toBeNull();
  });
});
