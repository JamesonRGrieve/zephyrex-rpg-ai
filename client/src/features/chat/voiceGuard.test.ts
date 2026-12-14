// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { forbidText } from '~/features/prompt/assemble';
import cases from '../../../../contract/voice-guard-cases.json';
import {
  completeText,
  metaBreak,
  narrateSegments,
  paragraphCut,
  plainDashes,
  replayOf,
  rollEcho,
  seatCut,
  speaksFor,
  strangerIn,
  unmarked,
  withoutTableLines,
} from './voiceGuard';

describe('roll lines read back (twin of VoiceGuard_test.py; scen195, 2026-12-13)', () => {
  it.each([
    'Quentin Ashford: Deception (medium). Rolled 12 (10 on the die) against 15: fails.',
    'Mira Kettle: Intelligence (medium).',
    'Rolled 15 (13 on the die) against 15: succeeds.',
    '[Roll] Mags Thornbury tries to coax the engine back to life: Persuasion (medium), DC 15. Success (15 or more): It roars. Failure: It does not. A natural 1: A backfire. A natural 20: It purrs.',
    'The Quay Watchman holds. Fennick Quill has not acted yet this round.',
    // scen198: the stakes split into Mags Thornbury's quoted lines, and their tail as narration.
    'Mags Thornbury (to everyone): "[Roll] Fennick Quill tries to scramble away: Athletics (medium), DC 15."',
    'Mags Thornbury (to everyone): "Success (15 or more): Fennick Quill slips away."',
    'Mags Thornbury (to everyone): "Failure: The watchman is too quick."',
    'A natural 1: Fennick Quill trips into a puddle. A natural 20: Fennick Quill vanishes like smoke.',
    // scen203: a shove's stakes, used on someone, never cast.
    "Fennick Quill uses Shove (knock prone) on the half-orc's two mates. To save: DC 11 Strength saving throw. Failed save: The target has the Prone condition. Saved: Nothing happens.",
  ])('%s is a roll echo', (line) => {
    expect(rollEcho(line)).toBe(true);
  });

  it('story that mentions a roll is none', () => {
    expect(rollEcho('The dice rattle across the table and the barkeep laughs.')).toBe(false);
    expect(rollEcho('Bram: Fine.')).toBe(false);
    expect(rollEcho('Delia Marsh (to everyone): "Failure is not an option, Mags."')).toBe(false);
  });

  it('takes the mark off a line of the story', () => {
    expect(unmarked('[Roll] The half-orc dockhand (to Sister Maelis Varn): "Forgiveness."')).toBe(
      'The half-orc dockhand (to Sister Maelis Varn): "Forgiveness."',
    );
    expect(unmarked('She said [Roll] twice.')).toBe('She said [Roll] twice.');
  });
});

describe('the voice guard cases both twins run', () => {
  it.each(cases.segment_cases)('$name', ({ text, cast, seat, segments }) => {
    expect(narrateSegments(text, cast, seat)).toEqual(segments);
  });
  it.each(cases.speaks_cases)('$name', ({ text, refs, hit }) => {
    expect(speaksFor(text, refs)).toEqual(hit);
  });
  it.each(cases.stranger_cases)('$name', ({ text, hit }) => {
    expect(strangerIn(text)).toEqual(hit);
  });
  it.each(cases.complete_cases)('$name', ({ text, complete }) => {
    expect(completeText(text)).toBe(complete);
  });
  it.each(cases.replay_cases)('$name', (one) => {
    const { text, earlier, hit } = one;
    const told: string[] = 'told' in one && Array.isArray(one.told) ? one.told : [];
    expect(replayOf(text, earlier, told)).toEqual(hit);
  });
  it.each(cases.runaway_cases)('$name', ({ text, cut }) => {
    expect(paragraphCut(text)).toBe(cut);
  });
  it.each(cases.forbid_cases)('$name', ({ forbid, text }) => {
    expect(forbidText(forbid)).toBe(text);
  });
  it.each(cases.seat_cut_cases)('$name', ({ text, seat, cut }) => {
    expect(seatCut(text, seat)).toBe(cut);
  });
  it.each(cases.dash_cases)('$name', ({ text, plain }) => {
    expect(plainDashes(text)).toBe(plain);
  });
  it.each(cases.meta_cases)('$name', ({ text, hit }) => {
    expect(metaBreak(text)).toEqual(hit);
  });
  it("a screen block stays the narrator's: its labelled rows are never speakers", () => {
    const parts = narrateSegments(
      'The arch wails.\n[screen: Auspex]\nCONTRABAND: LICENSED FIREARMS (x3)\nWARNING: SCAN INCOMPLETE\n[/screen]\nThe guards raise their weapons.',
      [{ id: 'horvec', name: 'Sergeant Horvec' }],
      'Dex',
    );
    expect(parts.every((part) => part.speaker_id === null && Reflect.get(part, 'speaker_name') == null)).toBe(true);
  });
});

// run105e's the-tavern-start-corin, 2026-12-08: roll_told saved word for word as the narration.
describe('instructionEcho', () => {
  it("drops a beat that repeats the prompt's own instruction, never a story line", async () => {
    const { instructionEcho } = await import('./voiceGuard');
    const leaked =
      "The table just rolled: «Corin Ashvale's attempt matches nothing the VTT can resolve in this fight: no blow is " +
      "struck.». Open your narration by showing that outcome as it fell, in the story's own words: the roll line is " +
      'already on the page, so never copy it. A hit lands and wounds by its damage, a miss misses, a failed check ' +
      'fails and a held turn is a pause. Never change, soften, skip or re-roll it, and tell no other blow than that one.';
    expect(instructionEcho(leaked)).toBe(true);
    expect(instructionEcho('The fire bolt sizzles past his shoulder and splashes against the wall beside him.')).toBe(false);
  });
});

describe('the store keeps no table words in a story line (twin of VoiceGuard_test.py; 2026-12-13)', () => {
  it('drops roll lines read back, takes the mark off, keeps the story', () => {
    const roll = '[Roll] Inspector Mira Kettle: Persuasion (medium). Rolled 12 (10 on the die) against 15: fails.';
    expect(withoutTableLines(roll)).toBe('');
    expect(withoutTableLines(`The barkeep glares.\n${roll}`)).toBe('The barkeep glares.');
    expect(withoutTableLines('[Roll] The barkeep glares.')).toBe('The barkeep glares.');
    expect(withoutTableLines('The dice rattle across the table.')).toBe('The dice rattle across the table.');
  });
});
