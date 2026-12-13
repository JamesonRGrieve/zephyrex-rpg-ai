// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/structured-cases.json';
import { ItemStream, type PartialItem, partialItems, retoldTexts, runText, structuredRuns, turnSchema } from './structured';

describe('the structured cases both twins run', () => {
  it('asks for the turn schema', () => {
    expect(turnSchema()).toEqual(cases.schema);
  });
  it.each(cases.partial_cases)('$name', ({ source, items }) => {
    expect(partialItems(source)).toEqual(items);
  });
  it(cases.stream_case.name, () => {
    const stream = new ItemStream(cases.people, cases.seat);
    expect(cases.stream_case.chunks.map((chunk) => stream.feed(chunk))).toEqual(cases.stream_case.events);
    expect([stream.cut, stream.mode]).toEqual([cases.stream_case.cut, cases.stream_case.mode]);
  });
  it(cases.prose_case.name, () => {
    const stream = new ItemStream(cases.people, cases.seat);
    expect(cases.prose_case.chunks.flatMap((chunk) => stream.feed(chunk))).toEqual([]);
    expect(stream.mode).toBe(cases.prose_case.mode);
  });
  it(cases.runs_case.name, () => {
    const whole = cases.partial_cases[1]?.items as PartialItem[];
    const { runs, cut } = structuredRuns(whole, cases.people, cases.seat);
    expect({ runs, cut }).toEqual({ runs: cases.runs_case.runs, cut: cases.runs_case.cut });
    expect(runs.map((run) => runText(run, cases.people))).toEqual(cases.text_cases);
  });
  it(cases.retold_case.name, () => {
    const whole = cases.partial_cases[1]?.items as PartialItem[];
    expect(retoldTexts(whole, cases.retold_case.earlier)).toEqual(
      new Set(cases.retold_case.retold.map((index) => whole[index]?.text)),
    );
  });
  it('finds an item restating what the turn was told (run100 chaos-corin, chat c4db49d3)', () => {
    const said: PartialItem = {
      text: 'Barrel-armed landlady with a cudgel under the bar.',
      fields: { kind: 'say' },
      has_text: true,
      closed: true,
    };
    const held: PartialItem = { text: '_Sister Maelis Varn holds._', fields: { kind: 'do' }, has_text: true, closed: true };
    const fresh: PartialItem = {
      text: 'Mags Thornbury slams her cudgel on the bar.',
      fields: { kind: 'do' },
      has_text: true,
      closed: true,
    };
    const told = ['Sister Maelis Varn holds.', 'Barrel-armed landlady with a cudgel under the bar.'];
    expect(retoldTexts([said, held, fresh], [], told)).toEqual(new Set([said.text, held.text]));
  });
  it(cases.described_case.name, () => {
    const { people, items, runs, cut } = cases.described_case;
    expect(structuredRuns(items as PartialItem[], people, '')).toEqual({ runs, cut });
  });
  it.each(cases.guard_cases)('$name', ({ latest, items, runs, cut }) => {
    expect(structuredRuns(items as PartialItem[], cases.people, cases.seat, latest)).toEqual({ runs, cut });
  });
});
