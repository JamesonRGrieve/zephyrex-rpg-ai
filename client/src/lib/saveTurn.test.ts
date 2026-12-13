// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A narration saved as its lines (lib/saveTurn.ts, out of the page's narrateAfter). */
import { describe, expect, it } from 'vitest';
import { type SaveDeps, narrationParts, newcomers, partFlags, saveParts, unmarkedParts } from './saveTurn';

const cast = [
  { id: 'mags', name: 'Mags' },
  { id: 'corin', name: 'Corin Ashvale' },
];

interface Saved {
  id: string;
  speaker_id: string | null;
  text: string;
  parent: string | null;
  index: number;
}

function recorder(stored: string[], people: Record<string, string | null> = {}) {
  const lines: Saved[] = [];
  const added: string[][] = [];
  const joined: string[] = [];
  const deps: SaveDeps<Saved> = {
    castNow: async () => stored,
    addToCast: async (ids) => {
      added.push([...ids]);
    },
    ensurePerson: async (name) => people[name] ?? null,
    append: async (part, parent, index) => {
      const line = { id: `l${lines.length + 1}`, ...part, parent, index };
      lines.push(line);
      return line;
    },
    onNewPerson: (id) => joined.push(id),
  };
  return { deps, lines, added, joined };
}

describe('narrationParts', () => {
  it("takes the reformat model's runs when it sorted the prose", () => {
    const runs = [
      {
        speaker_id: null,
        speaker_name: null,
        lines: [{ kind: 'narrate' as const, manner: null, target_id: null, target_name: null, text: 'Rain falls.' }],
      },
      {
        speaker_id: 'mags',
        speaker_name: null,
        lines: [{ kind: 'do' as const, manner: null, target_id: null, target_name: null, text: 'vaults the bar.' }],
      },
    ];
    expect(narrationParts({ text: 'ignored', runs }, cast, '', [], false)).toEqual([
      { speaker_id: null, text: 'Rain falls.' },
      { speaker_id: 'mags', text: 'Mags vaults the bar.' },
    ]);
  });

  it("makes a person's action in the prose their action line without the runs", () => {
    const parts = narrationParts({ text: 'Rain falls. Mags vaults the bar.' }, cast, '', [], false);
    expect(parts.map((part) => part.speaker_id)).toEqual([null, 'mags']);
  });
});

describe('unmarkedParts (the operator, 2026-12-13)', () => {
  it('takes the roll mark off and keeps a part that only repeats a roll, flagged on save', () => {
    const roll = 'Inspector Mira Kettle: Persuasion (medium). Rolled 12 (10 on the die) against 15: fails.';
    const parts = unmarkedParts([
      { speaker_id: 'bar', text: `[Roll] ${roll}` },
      { speaker_id: 'bar', text: '[Roll] Put the knife away, love.' },
    ] as Parameters<typeof unmarkedParts>[0]);
    expect(parts.map((part) => part.text)).toEqual([roll, 'Put the knife away, love.']);
    expect(partFlags(roll)?.map((one) => one.kind)).toEqual(['table_line']);
    expect(partFlags('Put the knife away, love.')).toBeNull();
  });
});

describe('newcomers', () => {
  it("lists each speaker the cast doesn't hold, once", () => {
    const parts = [
      { speaker_id: 'mags', text: 'a' },
      { speaker_id: 'corin', text: 'b' },
      { speaker_id: 'corin', text: 'c' },
      { speaker_id: null, text: 'd' },
    ];
    expect(newcomers(parts, ['mags'])).toEqual(['corin']);
  });
});

describe('saveParts', () => {
  it('saves each part under the last, after the cast takes in its newcomers once', async () => {
    const { deps, lines, added } = recorder(['mags']);
    const parts = [
      { speaker_id: null, text: 'Rain falls.' },
      { speaker_id: 'corin', text: 'Corin Ashvale ducks.' },
    ];
    const last = await saveParts(parts, 'Rain falls. Corin Ashvale ducks.', 'p0', ['mags'], deps);
    expect(added).toEqual([['corin']]);
    expect(lines.map((line) => [line.speaker_id, line.parent, line.index])).toEqual([
      [null, 'p0', 0],
      ['corin', 'l1', 1],
    ]);
    expect(last?.id).toBe('l2');
  });

  it("adds no one the stored cast already holds (the page's copy was stale)", async () => {
    const { deps, added } = recorder(['mags', 'corin']);
    await saveParts([{ speaker_id: 'corin', text: 'x' }], 'x', null, ['mags'], deps);
    expect(added).toEqual([]);
  });

  it("saves the whole text as the narrator's when there are no parts", async () => {
    const { deps, lines } = recorder([]);
    await saveParts([], 'Rain falls.', null, [], deps);
    expect(lines.map((line) => [line.speaker_id, line.text])).toEqual([[null, 'Rain falls.']]);
  });

  it('makes an unnamed speaker a person, or names them in the line when refused', async () => {
    const made = recorder([], { 'The barkeep': 'keep' });
    await saveParts([{ speaker_id: null, speaker_name: 'The barkeep', text: '"Out!"' }], '', null, [], made.deps);
    expect(made.lines.map((line) => [line.speaker_id, line.text])).toEqual([['keep', '"Out!"']]);
    expect(made.joined).toEqual(['keep']);
    const refused = recorder([]);
    await saveParts([{ speaker_id: null, speaker_name: 'The barkeep', text: '"Out!"' }], '', null, [], refused.deps);
    expect(refused.lines.map((line) => [line.speaker_id, line.text])).toEqual([[null, 'The barkeep: "Out!"']]);
    expect(refused.joined).toEqual([]);
  });
});
