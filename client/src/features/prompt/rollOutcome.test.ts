// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/roll-outcome-cases.json';
import { rollOutcome, rollQuoted } from './rollOutcome';

describe('the roll outcome cases both twins run', () => {
  it.each(cases.cases)('$name', (one) => {
    expect(rollOutcome(one.roll)).toBe(one.outcome);
    expect(rollQuoted(one.roll)).toBe('quoted' in one ? one.quoted : one.roll);
  });
});
