// SPDX-License-Identifier: AGPL-3.0-or-later
// @vitest-environment node
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/action-cases.json';
import { actionApart, actsWith, readLines, withScreens } from './StructuredLines';

describe('readLines', () => {
  it("an action told by its possessive is its actor's (build60's live run, 2026-11-24)", () => {
    expect(readLines("Delphine Halloway's spine stiffens further.", ['Delphine Halloway'])).toEqual([
      { kind: 'do', speaker: 'Delphine Halloway', target: null, text: "'s spine stiffens further." },
    ]);
  });
  it('an action that carries speech is the action, then a bubble', () => {
    expect(
      readLines('Brakka Ironmantle snorts, wiping foam from her beard. "Aye, I reckon most everyone has." She grins.', [
        'Brakka Ironmantle',
      ]),
    ).toEqual([
      { kind: 'do', speaker: 'Brakka Ironmantle', target: null, text: 'snorts, wiping foam from her beard.' },
      { kind: 'say', speaker: 'Brakka Ironmantle', target: null, manner: 'speak', text: 'Aye, I reckon most everyone has.' },
      { kind: 'do', speaker: 'Brakka Ironmantle', target: null, text: 'She grins.' },
    ]);
  });
  it('a word quoted inside an action stays in the action (the operator, 2026-12-13)', () => {
    const said =
      'Quentin Ashford draws his knife, stands up and moves for the door, indicating his intent to act on his "unhelpful" suggestion';
    expect(readLines(said, ['Quentin Ashford'], true)).toEqual([
      {
        kind: 'do',
        speaker: 'Quentin Ashford',
        target: null,
        text: 'draws his knife, stands up and moves for the door, indicating his intent to act on his "unhelpful" suggestion',
      },
    ]);
    // Speech still comes apart: after a word of saying, or a whole sentence quoted.
    expect(readLines('Quentin Ashford mutters "fine."', ['Quentin Ashford'], true)?.map((line) => line.kind)).toEqual([
      'do',
      'say',
    ]);
  });
  it('speech from someone the cast list does not know is still a bubble', () => {
    expect(readLines('The Barkeep (to Fennick): "Keep it out of the hearth."', ['Fennick'])).toEqual([
      { kind: 'say', speaker: 'The Barkeep', target: 'Fennick', manner: 'speak', text: 'Keep it out of the hearth.' },
    ]);
  });
  it('words, then what the speaker does after them on the same line', () => {
    expect(
      readLines('Sister Maelis Varn (to no one in particular): "The dignity of a house…" She shakes her head.', [
        'Sister Maelis Varn',
      ]),
    ).toEqual([
      {
        kind: 'say',
        speaker: 'Sister Maelis Varn',
        target: 'no one in particular',
        manner: 'speak',
        text: 'The dignity of a house…',
      },
      { kind: 'do', speaker: 'Sister Maelis Varn', target: null, text: 'She shakes her head.' },
    ]);
  });
  it('an action keeps what the actor does; the scene after it is narration', () => {
    expect(
      actionApart({
        kind: 'do',
        speaker: 'Mags Thornbury',
        target: null,
        text: 'blinks slowly. Around the room, fights are pausing mid-swing as people process this question.',
      }),
    ).toEqual([
      { kind: 'do', speaker: 'Mags Thornbury', target: null, text: 'blinks slowly.' },
      { kind: 'narrate', text: 'Around the room, fights are pausing mid-swing as people process this question.' },
    ]);
    expect(
      actionApart({ kind: 'do', speaker: 'Mags', target: null, text: 'wipes the bar. She sighs. Mags looks up.' }),
    ).toHaveLength(1);
  });
  it('a name followed by a noun is narration, not that person acting', () => {
    expect(
      readLines('The Rogue Trader vessel Fortune of Varn drifts dark.\nThe Acolyte sits up.', [
        'The Rogue Trader',
        'The Acolyte',
      ]),
    ).toEqual([
      { kind: 'narrate', text: 'The Rogue Trader vessel Fortune of Varn drifts dark.' },
      { kind: 'do', speaker: 'The Acolyte', target: null, text: 'sits up.' },
    ]);
    expect(actsWith('slowly turns')).toBe(true);
    expect(actsWith('sat up')).toBe(true);
    expect(actsWith('vessel drifts')).toBe(false);
  });
});

describe('withScreens', () => {
  const report = [
    "Narrator: The paper is official-looking, stamped with the city's seal.",
    'Narrator: [screen: Watch Report]',
    'Narrator: CASE FILE: HALLOWAY, O. - MISSING PERSON',
    'Narrator: DATE OF DISAPPEARANCE: 3 DAYS AGO',
    'Narrator: [/screen]',
    "Delphine Halloway's fingers tremble slightly as she sets down the paper.",
  ].join('\n');
  it("a screen block's narrator lines are one screen, a line each (build60's live run, 2026-11-24, chat d219ba90)", () => {
    expect(withScreens(readLines(report, ['Delphine Halloway']) ?? [])).toEqual([
      { kind: 'narrate', text: "The paper is official-looking, stamped with the city's seal." },
      {
        kind: 'screen',
        title: 'Watch Report',
        text: 'CASE FILE: HALLOWAY, O. - MISSING PERSON\nDATE OF DISAPPEARANCE: 3 DAYS AGO',
      },
      {
        kind: 'do',
        speaker: 'Delphine Halloway',
        target: null,
        text: "'s fingers tremble slightly as she sets down the paper.",
      },
    ]);
  });
  it('a block saved inside one narrator line is still a screen, the prose either side narration', () => {
    expect(
      withScreens([
        {
          kind: 'narrate',
          text: 'The paper is stamped. [screen: Watch Report] CASE FILE: HALLOWAY, O. [/screen] She looks up.',
        },
      ]),
    ).toEqual([
      { kind: 'narrate', text: 'The paper is stamped.' },
      { kind: 'screen', title: 'Watch Report', text: 'CASE FILE: HALLOWAY, O.' },
      { kind: 'narrate', text: 'She looks up.' },
    ]);
  });
});

describe('a typed action (contract/action-cases.json typed_cases)', () => {
  it.each(cases.typed_cases.map((one) => [one.name, one] as const))('%s', (_name, one) => {
    // The person's own typed line keeps every sentence of its action; a generated one splits at the world.
    expect(readLines(one.text, one.names, true)).toEqual(one.typed);
    expect(readLines(one.text, one.names)).toEqual(one.generated);
  });
});
