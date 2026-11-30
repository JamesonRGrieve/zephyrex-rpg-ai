// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The roll after a character acts (the operator, 2026-11-21: "After a character's turn, the decision
 * model must also decide if a roll is required and what roll, the system then makes the roll, and the
 * next turn is always the narrator narrating the result"). The decision is the server's
 * (POST /v1/ai_chat/needs_roll, features/chat/rollDecision.ts); the roll is the VTT's (rpg_dice test or
 * formula), or local dice where no dice route answers (lite). Mechanics are never invented by a model.
 */
import { lightOutcome } from './rollDecision';
import { csrfHeaders } from '@zephyrex/auth/lib/session';

export type NeededRoll =
  | {
      kind: 'test';
      personId: string;
      name: string;
      difficulty: string | null;
      label: string;
      /** The GM's discretion (the operator, 2026-11-30), rolled by the VTT's test: two d20s, the higher or lower. */
      advantage?: 'advantage' | 'disadvantage';
    }
  | { kind: 'formula'; personId: string | null; formula: string; label: string };

/** The decided roll after `characterId`'s line, or null (none, undecided, or any failure). */
export async function decideRoll(chatId: string, leafId: string, characterId: string): Promise<NeededRoll | null> {
  const response = await fetch('/api/v1/ai_chat/needs_roll', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders('POST') },
    body: JSON.stringify({ needs_roll: { chat_id: chatId, leaf_id: leafId, character_id: characterId } }),
  }).catch(() => null);
  if (response === null || !response.ok) return null;
  const answer = Object(Reflect.get(Object(await response.json().catch(() => null)), 'needs_roll')) as Record<
    string,
    unknown
  >;
  if (answer.decided !== true) return null;
  const label = typeof answer.label === 'string' ? answer.label : '';
  const personId = typeof answer.person_id === 'string' ? answer.person_id : characterId;
  if (answer.kind === 'test' && typeof answer.name === 'string')
    return {
      kind: 'test',
      personId,
      name: answer.name,
      difficulty: typeof answer.difficulty === 'string' ? answer.difficulty : null,
      label: label || answer.name,
      ...(answer.advantage === 'advantage' || answer.advantage === 'disadvantage' ? { advantage: answer.advantage } : {}),
    };
  // Mechanics are never invented by a model (CLAUDE.md): a formula is rolled only when the game
  // system supplied it (the operator, 2026-11-21: "Why did it roll 2d8 instead of a d20").
  if (answer.kind === 'formula' && typeof answer.formula === 'string' && answer.source === 'system')
    return { kind: 'formula', personId, formula: answer.formula, label: label || answer.formula };
  return null;
}

/** Local dice for a plain NdM(+K) formula (lite has no dice routes); null when it isn't one. */
export function rollLocally(formula: string, random: () => number = Math.random): number | null {
  const match = /^\s*(\d*)d(\d+)\s*([+-]\s*\d+)?\s*$/i.exec(formula);
  if (match === null) return null;
  const count = Number(match[1] || '1');
  const sides = Number(match[2]);
  if (count < 1 || count > 100 || sides < 2) return null;
  let total = Number((match[3] ?? '0').replace(/\s/g, ''));
  for (let die = 0; die < count; die += 1) total += 1 + Math.floor(random() * sides);
  return total;
}

async function post(path: string, body: object): Promise<unknown> {
  const response = await fetch(`/api${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders('POST') },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error(`${path} answered ${response.status}`);
  return response.json();
}

/**
 * What follows a test's numbers: its degrees only where the system has them (the operator, 2026-11-26: "DnD doesn't
 * have a degree's of success mechanic"; the VTT's d20 test reports none), and the natural roll, a d20's 20 or 1 (the
 * operator: "There's also no natural 20 mechanic implemented for DnD") or a percentile's 1 or 100.
 */
export function testTail(result: {
  degrees?: number | null;
  natural?: 'success' | 'failure' | null;
  natural_roll?: number | null;
}): string {
  const degrees = typeof result.degrees === 'number' ? `, ${result.degrees} degree${result.degrees === 1 ? '' : 's'}` : '';
  const natural =
    typeof result.natural_roll === 'number' && (result.natural_roll === 20 || result.natural_roll === 1)
      ? `, a natural ${result.natural_roll}`
      : result.natural
        ? `, a natural ${result.natural === 'success' ? '1' : '100'}`
        : '';
  return `${degrees}${natural}`;
}

/**
 * A test's roll line. A d20 test reads by its total, the die plus its modifiers, against the DC (build85's suite,
 * 2026-11-28: "Rolled 14 against 15: succeeds" showed the bare die of a 17, and the story check read the roll as
 * contradicted); a percentile test's roll is the number itself.
 */
export function testLine(who: string, label: string, answer: Record<string, unknown>): string {
  const outcome = answer.success === true ? 'succeeds' : 'fails';
  const tail = testTail(answer as Parameters<typeof testTail>[0]);
  return `${who}: ${label}. Rolled ${rolledOf(answer)} against ${String(answer.target)}: ${outcome}${tail}.`;
}

/** What a test rolled, as read against its target: a d20's total (the die beside it), else the roll itself. */
export function rolledOf(answer: { roll?: unknown; total?: unknown }): string {
  return typeof answer.total === 'number' && answer.total !== answer.roll
    ? `${String(answer.total)} (${String(answer.roll)} on the die)`
    : String(answer.roll);
}

/** Rolls the decided roll and answers the roll line: who rolled what, and how it fell. */
export async function makeRoll(
  roll: NeededRoll,
  who: string,
  /** The VTT's answer as it came, for the dice replay in the Context panel. */
  onResult?: (answer: unknown) => void,
): Promise<string> {
  if (roll.kind === 'test') {
    const test = {
      person_id: roll.personId,
      name: roll.name,
      modifiers: [],
      ...(roll.difficulty ? { difficulty: roll.difficulty } : {}),
    };
    // With the GM's edge or hindrance where the server judged one; a system whose test has none refuses it (422), and
    // the roll is made plain rather than not at all.
    let edge = roll.advantage;
    let raw: unknown;
    try {
      raw = await post('/v1/dice/test', { test: edge === undefined ? test : { ...test, advantage: edge } });
    } catch (error) {
      if (edge === undefined) throw error;
      edge = undefined;
      raw = await post('/v1/dice/test', { test });
    }
    onResult?.(raw);
    // Degrees only where the system has them, and a d20's natural 20 or 1 (the operator, 2026-11-26).
    const label = edge === undefined ? roll.label : `${roll.label}, with ${edge}`;
    return testLine(who, label, Reflect.get(Object(raw), 'test') as Record<string, unknown>);
  }
  let total: number | null = null;
  try {
    const raw = await post('/v1/dice/roll', { roll: { formula: roll.formula } });
    onResult?.(raw);
    const answer = Reflect.get(Object(raw), 'roll');
    const value = Reflect.get(Object(answer), 'total');
    total = typeof value === 'number' ? value : null;
  } catch {
    total = rollLocally(roll.formula);
  }
  if (total === null) throw new Error(`The dice (${roll.formula}) were not rolled`);
  const band = lightOutcome(total);
  return `${who}: rolled ${roll.label}: ${total}${band ? `, ${band}` : ''}.`;
}
