// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { outcomeOf, stakesLine, statedOutcomes, withOutcome } from './rollStakes';

// The operator's Missing Merchant feedback, 2026-12-11: what the roll is for, and every outcome, before the dice.
const STAKES = {
  goal: 'pass the plan off as a joke',
  success: 'The barkeep laughs it off',
  failure: 'The barkeep sends a boy for the watch.',
  critical_failure: 'The barkeep throws the party out into the rain.',
  critical_success: 'The barkeep stands the table a round.',
};
const D20 = { dc: 15, kind: 'd20-over' };

describe('rollStakes', () => {
  it('says the goal, the DC and every outcome before the dice', () => {
    expect(stakesLine('Quentin Ashford', 'Deception (medium)', D20, STAKES)).toBe(
      'Quentin Ashford tries to pass the plan off as a joke: Deception (medium), DC 15. Success (15 or more): The' +
        ' barkeep laughs it off. Failure: The barkeep sends a boy for the watch. A natural 1: The barkeep throws the' +
        ' party out into the rain. A natural 20: The barkeep stands the table a round.',
    );
  });

  it('acts on the outcome the roll came to, a natural roll first', () => {
    const fails = 'Quentin Ashford: Deception (medium). Rolled 8 (6 on the die) against 15: fails.';
    expect(outcomeOf(fails, D20, STAKES)).toBe(STAKES.failure);
    expect(outcomeOf('Q: Deception. Rolled 18 against 15: succeeds.', D20, STAKES)).toBe(STAKES.success);
    expect(outcomeOf('Q: Deception. Rolled 3 (1 on the die) against 15: fails, a natural 1.', D20, STAKES)).toBe(
      STAKES.critical_failure,
    );
    expect(outcomeOf('Q: Deception. Rolled 22 (20 on the die) against 15: succeeds, a natural 20.', D20, STAKES)).toBe(
      STAKES.critical_success,
    );
    expect(withOutcome(fails, D20, STAKES)).toBe(`${fails} As stated: The barkeep sends a boy for the watch.`);
  });

  it("reads a percentile pack's naturals the other way round", () => {
    const d100 = { dc: null, kind: 'd100-under' };
    expect(outcomeOf('Q: Charm. Rolled 1 against 45: succeeds, a natural 1.', d100, STAKES)).toBe(STAKES.critical_success);
    expect(stakesLine('Q', 'Charm', d100, STAKES)).toContain('Success: The barkeep laughs it off. Failure:');
  });

  it('reads the possible outcomes back from a stakes line, and nothing from any other line', () => {
    const read = statedOutcomes(stakesLine('Quentin Ashford', 'Deception (medium)', D20, STAKES));
    expect(read?.outcomes.map((one) => one.when)).toEqual([
      'Success (15 or more)',
      'Failure',
      'A natural 1',
      'A natural 20',
    ]);
    expect(read?.outcomes.map((one) => one.brings)).toEqual([
      'The barkeep laughs it off.',
      expect.any(String),
      expect.any(String),
      expect.any(String),
    ]);
    expect(statedOutcomes('Quentin Ashford: Deception (medium). Rolled 12 against 15: fails.')).toBeNull();
  });
});
