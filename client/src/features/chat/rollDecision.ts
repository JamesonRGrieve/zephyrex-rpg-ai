// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Whether a character's action needs a roll, and which (the operator, 2026-11-21; DESIGN's
 * needs_roll): the decision model chooses only among the campaign's system pack's options (the VTT's
 * test_options for the acting character), sheet or no sheet; with no system, no roll at all. The
 * caller rolls it through the VTT, posts the result as a roll line, and the narrator narrates it.
 * Pure, and held to contract/roll-decision-cases.json, which the SaaS server's RollDecision.py runs too.
 */
import { DECIDE_CERTAINTY, DECIDE_ROLL } from '~/contract';
import type { DecideAnswer, DecideQuestion } from '~/features/decide/decide';

/** The VTT's test_options for a character (the parts a decision reads). */
export interface TestOptions {
  characteristics: readonly { slug: string; name: string }[];
  skills: readonly { slug: string; name: string }[];
  difficulties: readonly { slug: string }[];
  default_difficulty: string;
  has_sheet: boolean;
}

export type RollPick =
  { kind: 'none' } | { kind: 'test'; name: string; difficulty: string; label: string; source: 'system' };

type Option = { kind: 'none' } | { kind: 'test'; name: string; label: string };

/** Whether a line is only speech (`Name (to X): "…"` on every line): asked with the speech instructions. */
export function isSpeech(line: string): boolean {
  const lines = line
    .split('\n')
    .map((one) => one.trim())
    .filter((one) => one !== '');
  return lines.length > 0 && lines.every((one) => /^[^"“(]*\([^)]*\)\s*:/u.test(one));
}

/**
 * Whether a line plainly attempts something uncertain, which decides only whether "no roll" is offered, never
 * whether the decision model is asked (the operator, 2026-11-25: "a roll should've been triggered and didn't").
 * Earlier: (the operator's play-test: "tries to slice the door's
 * cogitator" got no roll): a do line, not speech, with an attempt word in it. No model call.
 */
export function isAttempt(line: string): boolean {
  if (isSpeech(line)) return false;
  const words = line.toLowerCase().split(/[^\p{L}']+/u);
  return DECIDE_ROLL.attempt_words.some((word) => words.includes(word));
}

/**
 * The decision model's questions, and what each option picks. An attempt (isAttempt) is asked only which test (and how
 * hard). Any other line is first asked which kind of thing it is ("gate": the rule's kinds and the everyday ones,
 * contract decide_roll.gate_kinds), and which test separately, among the tests only: a roll is made when the kind
 * isn't an ordinary one (rollPick; the d1lab, 2026-11-26: AUC 0.92 against 0.49 for a yes/no gate). `speech` is no
 * longer read. Outside rules as written (`mode` narrative or hybrid) an attempt goes through the gate too, so it may be
 * no roll (contract decide_roll.$narrative_roll_kinds), as the server's roll_questions.
 */
export function rollQuestions(
  options: TestOptions | null,
  mode: string,
  actor: string,
  attempt = false,
  speech = false,
): { questions: Record<string, DecideQuestion>; picks: Record<string, Option> } {
  void speech;
  if (mode !== 'mechanical') attempt = false;
  const which = (attempt ? DECIDE_ROLL.attempt : DECIDE_ROLL.skill).replaceAll('{{actor}}', actor);
  // Mechanics are never a model's (the operator: "Why ... did it roll 2d8 instead of a d20"): only the
  // campaign's system's own tests, sheet or no sheet; with no system, no roll and no question.
  if (options === null) return { questions: {}, picks: {} };
  const tests: Record<string, Option> = {};
  for (const option of [...options.characteristics, ...options.skills]) {
    if (!(option.name in tests)) tests[option.name] = { kind: 'test', name: option.slug, label: option.name };
  }
  const picks: Record<string, Option> = attempt ? { ...tests } : { [DECIDE_ROLL.none]: { kind: 'none' }, ...tests };
  // Each option with what it covers, when the system's options have descriptions (contract decide_roll.$descriptions).
  const known: Record<string, string> = DECIDE_ROLL.descriptions;
  const told = new Map(
    [...options.characteristics, ...options.skills].map((option) => [
      option.name,
      (Reflect.get(Object(option), 'description') as string | undefined) ?? '',
    ]),
  );
  const described = Object.fromEntries(Object.keys(tests).map((name) => [name, told.get(name) || known[name] || '']));
  const anyDescribed = Object.values(described).some((text) => text !== '');
  return {
    questions: {
      ...(attempt
        ? {}
        : {
            gate: {
              type: 'choice',
              instructions: DECIDE_ROLL.gate_question.replaceAll('{{actor}}', actor),
              criteria: { ...DECIDE_ROLL.gate_kinds },
            },
          }),
      roll: { type: 'choice', instructions: which, criteria: anyDescribed ? described : Object.keys(tests) },
      difficulty: {
        type: 'choice',
        instructions: DECIDE_ROLL.difficulty,
        criteria: options.difficulties.map((difficulty) => difficulty.slug),
      },
    },
    picks,
  };
}

/** What the answers pick, or null when the roll question named no option. */
export function rollPick(
  answers: Readonly<Record<string, DecideAnswer | null | undefined>> | null | undefined,
  picks: Readonly<Record<string, Option>>,
  options: TestOptions | null,
  mode = 'mechanical',
): RollPick | null {
  // Asked first whether to roll at all (picks offer no roll): a roll only on a confident yes
  // (decide_certainty's "needs_roll: gate"); outside rules as written only the narrative roll kinds, at the narrative
  // gate's certainty (contract decide_roll.$narrative_roll_kinds), as the server's roll_pick.
  if (DECIDE_ROLL.none in picks) {
    const gate = answers?.gate;
    if (gate === undefined || gate === null || !('choice' in gate)) return null;
    const rules = mode === 'mechanical';
    const sure = DECIDE_CERTAINTY[rules ? 'needs_roll: gate' : 'needs_roll: gate narrative'];
    const ordinary: readonly string[] = DECIDE_ROLL.gate_ordinary;
    const stakes: readonly string[] = DECIDE_ROLL.narrative_roll_kinds;
    if (
      ordinary.includes(gate.choice) ||
      (!rules && !stakes.includes(gate.choice)) ||
      (typeof gate.probability === 'number' && gate.probability < sure)
    )
      return { kind: 'none' };
  }
  const answer = answers?.roll;
  if (answer === undefined || answer === null || !('choice' in answer)) return null;
  const option = picks[answer.choice];
  if (option === undefined) return null;
  if (option.kind === 'none') return { kind: 'none' };
  const asked = answers?.difficulty;
  const slugs = (options?.difficulties ?? []).map((difficulty) => difficulty.slug);
  const difficulty =
    asked !== undefined && asked !== null && 'choice' in asked && slugs.includes(asked.choice)
      ? asked.choice
      : (options?.default_difficulty ?? '');
  return { kind: 'test', name: option.name, difficulty, label: `${option.label} (${difficulty})`, source: 'system' };
}

/** The light dice style's outcome for a total (e.g. 2d6: 10+ full success, 7–9 partial, else a miss). */
export function lightOutcome(total: number): string {
  return DECIDE_ROLL.light.bands.find((band) => total >= band.at_least)?.outcome ?? '';
}
