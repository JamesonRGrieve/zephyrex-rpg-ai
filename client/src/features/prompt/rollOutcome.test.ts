// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/roll-outcome-cases.json';
import { rollOutcome } from './rollOutcome';

describe('the roll outcome cases both twins run', () => {
  it.each(cases.cases)('$name', ({ roll, outcome }) => {
    expect(rollOutcome(roll)).toBe(outcome);
  });
});
