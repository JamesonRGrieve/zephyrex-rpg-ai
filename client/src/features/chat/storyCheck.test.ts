// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { readStoryCheck, storyNote } from './storyCheck';

// The operator, 2026-11-28: decision-model questions that keep the story's structure, sanity, cohesion and flow.
describe('readStoryCheck', () => {
  it('reads the problems and events, and leaves out what is malformed', () => {
    const read = readStoryCheck({
      story_check: {
        checked: true,
        problems: [{ check: 'wounds', reason: 'Brakka acts as if unhurt (3/12 hit points).' }, { check: 'x' }],
        events: [
          { check: 'item_use', id: 'g1', name: 'Healing potion', applied: true },
          { check: 'time_passing', minutes: 480, rest: 'a long rest', applied: false },
          { name: 'no check' },
        ],
      },
    });
    expect(read).toEqual({
      problems: [{ check: 'wounds', reason: 'Brakka acts as if unhurt (3/12 hit points).' }],
      events: [
        { check: 'item_use', id: 'g1', name: 'Healing potion', applied: true },
        { check: 'time_passing', minutes: 480, rest: 'a long rest', applied: false },
      ],
    });
  });
  it('is null when nothing was checked', () => {
    expect(readStoryCheck({ story_check: { checked: false } })).toBeNull();
    expect(readStoryCheck(null)).toBeNull();
  });
});

describe('storyNote', () => {
  it('names every problem, one after another', () => {
    expect(
      storyNote([
        { check: 'wounds', reason: 'Brakka acts as if unhurt.' },
        { check: 'tone', reason: 'The line breaks the tone.' },
      ]),
    ).toBe('Brakka acts as if unhurt. The line breaks the tone.');
  });

  it('reads a theft: whose the item was and whether they saw it (the operator, 2026-11-29)', () => {
    const read = readStoryCheck({
      story_check: {
        checked: true,
        problems: [],
        events: [{ check: 'pickup', id: 'i1', name: 'Tankard', applied: true, theft: true, owner: 'Brannoc', seen: true }],
      },
    });
    expect(read?.events[0]).toEqual({
      check: 'pickup',
      id: 'i1',
      name: 'Tankard',
      applied: true,
      theft: true,
      seen: true,
      owner: 'Brannoc',
    });
  });

  it('reads something taken that the records do not hold: the verdict, the luck and the VTT roll (2026-12-03)', () => {
    const read = readStoryCheck({
      story_check: {
        checked: true,
        problems: [],
        events: [
          { check: 'item_find', verdict: 'here', name: 'Tankard', id: 'k1', applied: true },
          {
            check: 'item_find',
            verdict: 'luck',
            chance: 25,
            roll_text: 'Fennick: luck, 25%. Rolled 42: no luck.',
            lucky: false,
            applied: false,
          },
          { check: 'item_find', verdict: 'absent', note: 'Fennick finds no such thing here.', applied: false },
          { check: 'item_find', verdict: 'maybe', applied: false },
        ],
      },
    });
    expect(read?.events).toEqual([
      { check: 'item_find', verdict: 'here', name: 'Tankard', id: 'k1', applied: true },
      {
        check: 'item_find',
        verdict: 'luck',
        chance: 25,
        roll_text: 'Fennick: luck, 25%. Rolled 42: no luck.',
        lucky: false,
        applied: false,
      },
      { check: 'item_find', verdict: 'absent', note: 'Fennick finds no such thing here.', applied: false },
      { check: 'item_find', applied: false },
    ]);
  });
});
