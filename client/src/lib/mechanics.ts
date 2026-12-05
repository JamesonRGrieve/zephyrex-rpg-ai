// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Dice a model wrote itself (Zephyrex RPG's live test, 2026-11-23: "Tam Quickfoot rolls Initiative:
 * [roll=1d20+6]"). Mechanics are never a model's: the stream says mechanics_problem and the client asks
 * again with forbid {reason: "mechanics", note}. The twin of ai_chat/Mechanics.py, held to
 * contract/mechanics-cases.json.
 */
import { REASONING } from '~/contract';
import { splitReasoning } from '~/features/prompt/assemble';

const PATTERNS: readonly RegExp[] = [
  // A roll macro: [roll=1d20+6], [roll: 2d6].
  /\[roll\s*[=:][^\]]*\]/giu,
  // "Tam Quickfoot rolls Initiative:": someone rolling a named test, then a result.
  /\b[A-Z][\w'’-]*(?: [A-Z][\w'’-]*){0,3} rolls? (?:for )?[A-Z][\w ]{0,30}:/gu,
  // Dice notation outside a macro: 1d20, 2d6+3.
  /(?<![\w=[])\d+d\d+(?:\s*[+-]\s*\d+)?\b/gu,
  // A rolled number: "rolls a 17", "rolled an 8".
  /\brol(?:ls|led) an? \d+\b/giu,
  // A roll announced: "I'll roll for both characters - …" (live run 4, chat aa050327).
  /\b(?:I'll|I will|let me) roll\b[^.!?]*/giu,
  // A labelled roll's result, and a roll against a target number (build89's suite, The Red Hand Bandits: "Attack
  // roll: 10 (8 + 2) vs AC 15 → MISS" in the narration, for a javelin the VTT never rolled).
  /\b(?:[A-Za-z]+ )?roll:\s*\d+\b/giu,
  /\bvs\.?\s*(?:AC|DC)\s*\d+\b/giu,
  // A difficulty told in the story (build97's Tavern Start: "(DC 13 Investigation to spot)"): the table's, never the story's.
  /(?<!vs\.? )\bDC\s*\d+(?:\s+[A-Z][a-z]+(?: \([A-Z][a-z ]+\))?)?/giu,
  // The VTT's own result lines, copied into the narration (build94's suite, Down the Silverrun: "Ansel Brook attacks
  // Gorm Hammerlee (rolled 8): hit, 9 damage; 2 HP left." for an attack the VTT never made): the roll, the damage
  // and the hit points left.
  /\(rolled \d+\)/giu,
  // A test's result as the VTT tells it (rollStep.ts), written by a story turn itself (run100's Tavern Start, chat
  // 384aeff4: Ysolde Varrin's turn was "Garrow Venn: Perception (medium). Rolled 17 against 15: succeeds.").
  /\brolled \d+ against \d+\b/giu,
  /(?<![\w+-])\d+ damage\b/giu,
  /\b\d+ (?:HP|hit points?) left\b/giu,
  // A roll called for (build96's Tavern Start: "Anyone watching him: make an Insight check"): the table decides who
  // rolls what, never the story. Initiative stays the GM's call.
  /\b[Rr]oll (?:for |an? )?(?!Initiative\b)[A-Z][a-z]+(?: [A-Z][a-z]+)?\b/gu,
  /\b[Mm]ak(?:e|es|ing) (?:an? |your )?[A-Z][a-z]+(?: \([A-Z][a-z ]+\))? (?:check|save|saving throw)\b/gu,
];
/** "Brenna gets 11": a result, but only in a reply that mentions rolling (else a price, a count). */
const RESULT = /\b[A-Z][\w'’-]* gets? (?:a )?\d+\b/gu;

/** The spans of dice a model wrote itself, in the order the patterns find them; [] for none. */
export function inventedRolls(text: string): string[] {
  const thinks = REASONING.pairs.some(([opening]) => text.includes(opening as string));
  const answer = thinks ? splitReasoning(text).reply : text;
  const found: string[] = [];
  const patterns = /\broll/iu.test(answer) ? [...PATTERNS, RESULT] : PATTERNS;
  for (const pattern of patterns) {
    for (const match of answer.matchAll(pattern)) {
      const span = match[0].trim();
      if (span !== '' && !found.includes(span)) found.push(span);
    }
  }
  return found;
}
