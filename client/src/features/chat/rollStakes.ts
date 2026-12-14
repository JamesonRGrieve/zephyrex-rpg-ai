// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * What a roll is for and what each way it falls brings, said before the dice, then acted on (the operator's Missing
 * Merchant feedback, 2026-12-11: "We have no idea what they're rolling for. What's the goal?" and "The outcomes must be
 * stated before the roll, then acted on. Failure and success thresholds including crit fail and nat 20."). The goal and
 * the outcomes are the server's summary model's (POST /v1/ai_chat/roll_stakes); the DC is the VTT's
 * (/v1/dice/test-options) and the natural rolls are the die's: mechanics are never a model's (contract roll_stakes).
 */
import { csrfHeaders } from '@zephyrex/auth/lib/session';

export interface Stakes {
  goal: string;
  success: string;
  failure: string;
  critical_failure: string;
  critical_success: string;
}

/** The test's threshold: the VTT's DC for its difficulty (a d20 pack's), and which die faces are the natural ones. */
export interface Threshold {
  dc: number | null;
  /** d20-over: a 1 fails worst, a 20 succeeds best; d100-under: a 1 succeeds best, a 100 fails worst. */
  kind: string;
}

async function post(path: string, body: object): Promise<unknown> {
  const response = await fetch(`/api${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders('POST') },
    body: JSON.stringify(body),
  }).catch(() => null);
  if (response === null || !response.ok) return null;
  return response.json().catch(() => null);
}

const text = (value: unknown): string => (typeof value === 'string' ? value.trim() : '');

/** The stakes of `characterId`'s decided roll, or null (no model, or an answer missing any of them). */
export async function rollStakes(
  chatId: string,
  leafId: string,
  characterId: string,
  label: string,
): Promise<Stakes | null> {
  const answer = Object(
    Reflect.get(
      Object(
        await post('/v1/ai_chat/roll_stakes', {
          roll_stakes: { chat_id: chatId, leaf_id: leafId, character_id: characterId, label },
        }),
      ),
      'roll_stakes',
    ),
  ) as Record<string, unknown>;
  if (answer.decided !== true) return null;
  const stakes = {
    goal: text(answer.goal),
    success: text(answer.success),
    failure: text(answer.failure),
    critical_failure: text(answer.critical_failure),
    critical_success: text(answer.critical_success),
  };
  return Object.values(stakes).every((one) => one !== '') ? stakes : null;
}

/** The VTT's threshold for a test of `personId` at `difficulty` (the pack's default when null). */
export async function testThreshold(personId: string, difficulty: string | null): Promise<Threshold> {
  const options = Object(
    Reflect.get(Object(await post('/v1/dice/test-options', { options: { person_id: personId } })), 'options'),
  ) as Record<string, unknown>;
  const wanted = difficulty ?? text(options.default_difficulty);
  const levels = Array.isArray(options.difficulties) ? (options.difficulties as Record<string, unknown>[]) : [];
  const level = levels.find((one) => one.slug === wanted);
  return { dc: typeof level?.dc === 'number' ? level.dc : null, kind: text(options.test_kind) || 'd20-over' };
}

const ending = (sentence: string): string => (/[.!?…]$/u.test(sentence) ? sentence : `${sentence}.`);

/** The line said before the dice: the goal, the roll and its DC, then what success, failure and each natural bring. */
export function stakesLine(who: string, label: string, threshold: Threshold, stakes: Stakes): string {
  const dc = threshold.dc === null ? '' : `, DC ${String(threshold.dc)}`;
  const success = threshold.dc === null ? 'Success' : `Success (${String(threshold.dc)} or more)`;
  const [worst, best] = threshold.kind === 'd100-under' ? ['A roll of 100', 'A roll of 1'] : ['A natural 1', 'A natural 20'];
  return [
    `${who} tries to ${stakes.goal.replace(/[.!?]$/u, '')}: ${label}${dc}.`,
    `${success}: ${ending(stakes.success)}`,
    `Failure: ${ending(stakes.failure)}`,
    `${worst}: ${ending(stakes.critical_failure)}`,
    `${best}: ${ending(stakes.critical_success)}`,
  ].join(' ');
}

/**
 * The stated outcome the roll line's result calls for (read from the line as finally rolled, an inspiration re-roll
 * included): a natural roll's first, then success or failure.
 */
export function outcomeOf(rollLine: string, threshold: Threshold, stakes: Stakes): string {
  const natural = /a natural (\d+)/u.exec(rollLine)?.[1];
  const d100 = threshold.kind === 'd100-under';
  if (natural === (d100 ? '1' : '20')) return stakes.critical_success;
  if (natural === (d100 ? '100' : '1')) return stakes.critical_failure;
  return /: succeeds\b/u.test(rollLine) ? stakes.success : stakes.failure;
}

/** The roll line with the stated outcome it came to, for the narrator to tell (roll_told reads the newest roll line). */
export function withOutcome(rollLine: string, threshold: Threshold, stakes: Stakes): string {
  return `${rollLine} As stated: ${ending(outcomeOf(rollLine, threshold, stakes))}`;
}

/** One way a roll can fall and what it brings, as the stakes line said it before the dice. */
export interface StatedOutcome {
  /** "Success (15 or more)", "Failure", "A natural 1", "A natural 20" (or the d100 pack's "A roll of 100/1"). */
  when: string;
  brings: string;
}

/**
 * The goal and the possible outcomes in a stakes line (stakesLine's own shape), for a roll's details (the operator,
 * 2026-12-13: "I need to see the possible outcomes of every dice roll in the details"); null for any other line.
 */
export function statedOutcomes(line: string): { goal: string; outcomes: StatedOutcome[] } | null {
  const said =
    /^(.*? tries to .*?: [^.]*?\.) (Success(?: \(\d+ or more\))?): (.*?) (Failure): (.*?) (A natural 1|A roll of 100): (.*?) (A natural 20|A roll of 1): (.*)$/su.exec(
      line.trim(),
    );
  if (said === null) return attackOutcomes(line.trim());
  const [, goal = '', ...rest] = said;
  const outcomes: StatedOutcome[] = [];
  for (let index = 0; index + 1 < rest.length; index += 2)
    outcomes.push({ when: rest[index] ?? '', brings: (rest[index + 1] ?? '').trim() });
  return { goal, outcomes };
}

/** An attack's outcomes line (combat.ts attackStakesLine): whom, with what, then each labelled outcome. */
function attackOutcomes(line: string): { goal: string; outcomes: StatedOutcome[] } | null {
  // A grapple or shove is used on someone, never cast (combat.ts attackStakesLine, scen203).
  const opened = /^(.*? (?:attacks .*? with|casts .*? at|uses .*? on) .*?\.) ((?:To hit|To save): .*)$/su.exec(line);
  if (opened === null) return null;
  const [, goal = '', rest = ''] = opened;
  const parts = rest.split(/ (?=(?:To hit|To save|Hit|Miss|Failed save|Saved|Critical|Fumble): )/u);
  const outcomes = parts.flatMap((part) => {
    const at = part.indexOf(': ');
    return at === -1 ? [] : [{ when: part.slice(0, at), brings: part.slice(at + 2).trim() }];
  });
  return outcomes.length >= 2 ? { goal, outcomes } : null;
}
