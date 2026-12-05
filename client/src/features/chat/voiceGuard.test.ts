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
  seatCut,
  speaksFor,
  strangerIn,
} from './voiceGuard';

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
