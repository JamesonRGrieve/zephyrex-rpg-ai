// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/output-flags-cases.json';
import { type OutputFlag, flag, found, merged, withFlag } from './outputFlags';

describe('outputFlags (contract/output-flags-cases.json, twin of OutputFlags.py)', () => {
  it.each(cases.flag_cases)('$name', ({ kind, spans, flag: expected }) => {
    expect(flag(kind, spans, cases.seat)).toEqual(expected);
  });
  it(cases.merge_case.name, () => {
    let flags: OutputFlag[] | null = null;
    for (const [kind, spans] of cases.merge_case.steps as [string, string[]][])
      flags = withFlag(flags, kind, spans, cases.seat);
    expect(flags).toEqual(cases.merge_case.flags);
    expect(merged([flags?.slice(0, 1), flags?.slice(1)], cases.seat)).toEqual(cases.merge_case.flags);
  });
  it.each(cases.found_cases)('$name', ({ text, flags }) => {
    expect(found(text, cases.seat)).toEqual(flags);
  });
});

// scen203, 2026-12-14 (twin of OutputFlags_test.py): Delia Marsh spoke a roll and its stated outcomes (c5f7182a), and a
// line saved under the seat's name told the seat's search (5e0685e9).
describe("outputFlags on scen203's lines", () => {
  const kinds = (text: string) => (found(text, cases.seat) ?? []).map((one: OutputFlag) => one.kind);
  it('flags a roll spoken by a character', () => {
    const delia =
      'Delia Marsh (to everyone): "[Roll] Fennick Quill tries to remember if he saw anyone enter or leave through the' +
      ' Lantern\'s cellar door while he was losing at bones: Recall (medium), DC 13."';
    expect(kinds(delia)).toContain('table_line');
  });
  it("flags the seat's search told under the seat's name", () => {
    const search =
      'Fennick Quill completes his careful examination but finds nothing suspicious, the lockbox appears to be precisely' +
      ' what it seems, a simple strongbox with no additional protections.';
    expect(kinds(search)).toContain('seat_acted');
  });
});
