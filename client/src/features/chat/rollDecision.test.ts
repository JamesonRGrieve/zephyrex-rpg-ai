// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/roll-decision-cases.json';
import { DECIDE_ROLL } from '~/contract';
import type { DecideAnswer } from '~/features/decide/decide';
import { type TestOptions, isAttempt, lightOutcome, rollPick, rollQuestions } from './rollDecision';

describe('the roll decision cases both twins run', () => {
  it.each(cases.question_cases)('$name', (one) => {
    const attempt = 'attempt' in one ? one.attempt : false;
    const speech = 'speech' in one ? one.speech : false;
    expect(rollQuestions(one.options as TestOptions | null, one.mode, one.actor, attempt, speech)).toEqual({
      questions: one.questions,
      picks: one.picks,
    });
  });
  it.each(cases.pick_cases_5e)('$name', ({ answers, pick }) => {
    const options = cases.options_5e as TestOptions;
    const { picks } = rollQuestions(options, 'narrative', 'Fennick');
    expect(rollPick(answers as Record<string, DecideAnswer>, picks, options)).toEqual(pick);
  });
  it.each(cases.narrative_pick_cases_5e)('$name', ({ answers, pick }) => {
    const options = cases.options_5e as TestOptions;
    const { picks } = rollQuestions(options, 'narrative', 'Fennick');
    expect(rollPick(answers as Record<string, DecideAnswer>, picks, options, 'narrative')).toEqual(pick);
  });
  it.each(cases.attempt_cases)('an attempt: $line', ({ line, attempt }) => {
    expect(isAttempt(line)).toBe(attempt);
  });
  it.each(cases.pick_cases)('$name', ({ answers, pack, pick }) => {
    const options = pack ? (cases.options as TestOptions) : null;
    const { picks } = rollQuestions(options, 'narrative', 'Kord');
    expect(rollPick(answers as Record<string, DecideAnswer> | null, picks, options)).toEqual(pick);
  });
  it.each(cases.outcome_cases)('a light roll of $total', ({ total, outcome }) => {
    expect(lightOutcome(total)).toBe(outcome);
  });
});

describe('narrative play rolls far less (the operator, 2026-12-02)', () => {
  const options = cases.options as TestOptions;
  it('an attempt goes through the gate outside rules as written', () => {
    expect('gate' in rollQuestions(options, 'narrative', 'Kord', true).questions).toBe(true);
    expect('gate' in rollQuestions(options, 'mechanical', 'Kord', true).questions).toBe(false);
  });
  it('only the narrative roll kinds roll, and only when sure', () => {
    const { picks } = rollQuestions(options, 'narrative', 'Kord');
    const roll = Object.keys(picks).find((name) => picks[name]?.kind === 'test') ?? '';
    const stake = DECIDE_ROLL.narrative_roll_kinds[0] ?? '';
    const sure = (choice: string, probability: number) => ({
      gate: { choice, probability },
      roll: { choice: roll },
    });
    expect(rollPick(sure('searching for something hidden', 0.9), picks, options, 'narrative')).toEqual({ kind: 'none' });
    expect(rollPick(sure(stake, 0.3), picks, options, 'hybrid')).toEqual({ kind: 'none' });
    expect(rollPick(sure(stake, 0.9), picks, options, 'narrative')?.kind).toBe('test');
    expect(rollPick(sure('searching for something hidden', 0.3), picks, options, 'mechanical')?.kind).toBe('test');
  });
});
