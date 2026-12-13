// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * What the checks find in a model's line, kept beside it as written (contract output_flags; the operator, 2026-12-13:
 * "You've been covering up prompt flaws by auto rewriting and trying to pass that off as quality and it ends now").
 * Each finding is a flag {kind, note, spans} on the saved line; nothing here changes a reply. The twin of
 * ai_chat/OutputFlags.py, held to contract/output-flags-cases.json.
 */
import { OUTPUT_FLAGS } from '~/contract';
import { instructionEcho, rollEcho, seatCut, unmarked } from './voiceGuard';

export type FlagKind = (typeof OUTPUT_FLAGS.kinds)[number];

export interface OutputFlag {
  kind: string;
  note: string;
  spans: string[];
}

const ENDED = /([.!?\u2026]["\u201d\u2019']?)\.$/u;

function span(text: string): string {
  const one = text
    .split(/\s+/u)
    .filter((word) => word !== '')
    .join(' ');
  const limit = OUTPUT_FLAGS.span_characters;
  return one.length <= limit ? one : `${one.slice(0, limit - 1).trimEnd()}\u2026`;
}

/** A finding of `kind` with the words it found, its note filled; null when it found nothing. */
export function flag(kind: string, spans: readonly string[], seat = ''): OutputFlag | null {
  const found = spans.filter((one) => one.trim() !== '').map(span);
  if (found.length === 0) return null;
  if (!(OUTPUT_FLAGS.kinds as readonly string[]).includes(kind)) throw new Error(`Unknown flag kind: ${kind}`);
  const note = (OUTPUT_FLAGS.notes as Record<string, string>)[kind] ?? '';
  const filled = note
    .replaceAll('{{seat}}', seat || 'the player')
    .replaceAll('{{spans}}', found.join(OUTPUT_FLAGS.spans_joiner));
  return { kind, note: filled.replace(ENDED, '$1'), spans: found };
}

/**
 * `flags` with one more finding (none added when it found nothing; null stays null): a kind already flagged gains the
 * new spans (each once), else the finding is added, at most max_flags.
 */
export function withFlag(
  flags: readonly OutputFlag[] | null,
  kind: string,
  spans: readonly string[],
  seat = '',
): OutputFlag[] | null {
  const fresh = spans.filter((one) => one.trim() !== '');
  const had = (flags ?? []).find((one) => one.kind === kind);
  if (had !== undefined) {
    const more = fresh.map(span).filter((one) => !had.spans.includes(one));
    const found = flag(kind, [...had.spans, ...more], seat);
    return (flags ?? []).map((one) => (one === had && found !== null ? found : { ...one }));
  }
  const found = flag(kind, fresh, seat);
  if (found === null) return flags && flags.length > 0 ? flags.map((one) => ({ ...one })) : null;
  return [...(flags ?? []).map((one) => ({ ...one })), found].slice(0, OUTPUT_FLAGS.max_flags);
}

/** Flags from several checks as one list, one per kind with every span found; null when empty. */
export function merged(lists: readonly (readonly OutputFlag[] | null | undefined)[], seat = ''): OutputFlag[] | null {
  let out: OutputFlag[] | null = null;
  for (const flags of lists) for (const one of flags ?? []) out = withFlag(out, one.kind, one.spans, seat);
  return out;
}

/** The lines of a story line that only repeat the table's own words: a roll, its stated outcomes or a hold. */
export function tableLines(text: string): string[] {
  return text
    .split('\n')
    .filter((line) => line.trim() !== '' && (line.trimStart().startsWith('[Roll]') || rollEcho(unmarked(line))))
    .map((line) => line.trim());
}

/** The lines that only repeat one of the prompt's instructions (instructionEcho). */
export function instructionLines(text: string): string[] {
  return text
    .split('\n')
    .filter((line) => line.trim() !== '' && instructionEcho(line))
    .map((line) => line.trim());
}

/** Where a narration writes what the seat does by choice: the text from the first such sentence on, as one span. */
export function seatSpans(text: string, seat: string): string[] {
  if (seat === '' || text.trim() === '') return [];
  const cut = seatCut(text, seat);
  const rest = text.startsWith(cut) ? text.slice(cut.length).trim() : '';
  return rest === '' ? [] : [rest];
}

/** Every finding of the save-time checks on a narration, as flags; null when there are none. */
export function found(text: string, seat: string): OutputFlag[] | null {
  let flags: OutputFlag[] | null = null;
  flags = withFlag(flags, 'instruction_echo', instructionLines(text), seat);
  flags = withFlag(flags, 'table_line', tableLines(text), seat);
  flags = withFlag(flags, 'seat_acted', seatSpans(text, seat), seat);
  return flags;
}
