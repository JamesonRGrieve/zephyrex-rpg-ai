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
