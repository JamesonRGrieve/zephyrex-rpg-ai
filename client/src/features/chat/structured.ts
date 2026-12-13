// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Schema-constrained turns (the operator, 2026-11-21: "Still fucking up dialogue with the narrator and
 * character sections"): the model answers JSON `{"items": [{kind, speaker, target, manner, text}]}`, so
 * every beat is credited by construction, never by splitting prose. Three pure parts, held to
 * contract/structured-cases.json with ai_chat/Structured.py:
 * - turnSchema: the JSON schema a chat API is asked for (response_format json_schema);
 * - ItemStream: the streaming answer read as it comes, each item's start, text and end;
 * - structuredRuns: the finished items as messages, one per speaker run, every item kept and what it does flagged.
 */
import { PLAYER_LINES, STRUCTURED } from '~/contract';
import { type Manner, type PlayerLine, formatPlayerLines } from './playerLines';
import { type OutputFlag, seatSpans, withFlag } from './outputFlags';
import { echoOf, instructionEcho, replayOf, rollEcho, unmarked } from './voiceGuard';

export type ItemKind = (typeof STRUCTURED.kinds)[number];

/** The JSON schema for one turn. `text` comes last, so an item's other fields are known before it streams. */
// A speech line's own tag: who, to whom, then the quoted words. Twin of Structured.py's _TAGGED.
const TAGGED = /^([^()\n:"“”]{2,60}?) \(to ([^)\n]+)\): ["“]([\s\S]*?)["”]$/u;

export function turnSchema(): Record<string, unknown> {
  const nullable = (description: string) => ({ type: ['string', 'null'], description });
  return {
    type: 'object',
    properties: {
      items: {
        type: 'array',
        items: {
          type: 'object',
          properties: {
            kind: { type: 'string', enum: [...STRUCTURED.kinds] },
            speaker: nullable(STRUCTURED.descriptions.speaker),
            target: nullable(STRUCTURED.descriptions.target),
            manner: { type: ['string', 'null'], enum: [...PLAYER_LINES.manners, null] },
            text: { type: 'string', description: STRUCTURED.descriptions.text },
          },
          required: ['kind', 'speaker', 'target', 'manner', 'text'],
          additionalProperties: false,
        },
      },
    },
    required: ['items'],
    additionalProperties: false,
  };
}

/** One item as far as it has been read: its fields, its text so far, and whether each is finished. */
export interface PartialItem {
  fields: Record<string, string | null>;
  /** Whether the `text` key has been reached (its value may still be streaming). */
  has_text: boolean;
  text: string;
  closed: boolean;
}

/** A JSON string from `at` (just past its opening quote): its value so far, and the index past its close (-1 if open). */
function readString(source: string, at: number): { value: string; end: number } {
  let value = '';
  let index = at;
  const escapes: Record<string, string> = { '"': '"', '\\': '\\', '/': '/', n: '\n', t: '\t', r: '\r', b: '\b', f: '\f' };
  while (index < source.length) {
    const char = source[index] ?? '';
    if (char === '"') return { value, end: index + 1 };
    if (char === '\\') {
      const next = source[index + 1];
      if (next === undefined) break;
      if (next === 'u') {
        const hex = source.slice(index + 2, index + 6);
        if (hex.length < 4) break;
        value += String.fromCharCode(Number.parseInt(hex, 16));
        index += 6;
        continue;
      }
      value += escapes[next] ?? next;
      index += 2;
      continue;
    }
    value += char;
    index += 1;
  }
  return { value, end: -1 };
}

/** The items in a (possibly unfinished) answer, as far as they can be read. */
export function partialItems(source: string): PartialItem[] {
  const items: PartialItem[] = [];
  const key = /"items"\s*:\s*\[/u.exec(source);
  if (key === null) return items;
  let index = key.index + key[0].length;
  const skip = () => {
    while (index < source.length && /[\s,]/u.test(source[index] ?? '')) index += 1;
  };
  for (;;) {
    skip();
    if (source[index] !== '{') return items;
    index += 1;
    const item: PartialItem = { fields: {}, has_text: false, text: '', closed: false };
    items.push(item);
    for (;;) {
      skip();
      if (index >= source.length) return items;
      if (source[index] === '}') {
        item.closed = true;
        index += 1;
        break;
      }
      if (source[index] !== '"') return items;
      const name = readString(source, index + 1);
      if (name.end === -1) return items;
      index = name.end;
      while (index < source.length && /\s/u.test(source[index] ?? '')) index += 1;
      if (source[index] !== ':') return items;
      index += 1;
      while (index < source.length && /\s/u.test(source[index] ?? '')) index += 1;
      if (index >= source.length) return items;
      if (source[index] === '"') {
        const value = readString(source, index + 1);
        if (name.value === 'text') {
          item.has_text = true;
          item.text = value.value;
        } else if (value.end !== -1) item.fields[name.value] = value.value;
        if (value.end === -1) return items;
        index = value.end;
      } else {
        const token = /^[^,}\s]+/u.exec(source.slice(index));
        if (token === null || index + token[0].length >= source.length) return items;
        if (name.value !== 'text') item.fields[name.value] = token[0] === 'null' ? null : token[0];
        index += token[0].length;
      }
    }
  }
}

export interface ItemStart {
  index: number;
  kind: ItemKind;
  speaker: string | null;
  speaker_id: string | null;
  target: string | null;
  manner: string | null;
}
export type ItemEvent =
  | { type: 'item_start'; item: ItemStart }
  | { type: 'item_text'; index: number; delta: string }
  | { type: 'item_end'; index: number; text: string };

const same = (a: string, b: string): boolean => a.trim().toLowerCase() === b.trim().toLowerCase();

/**
 * Whether `said` is this person: their name, or an alias, among them how the party sees them unnamed (the server's
 * Naming.described_people; run100's chaos-corin, chat c4db49d3: "The barrel-armed landlady" was Mags Thornbury's line,
 * saved as a narrator's under that label).
 */
const called = (person: { name: string; aliases?: readonly string[] }, said: string): boolean =>
  same(person.name, said) || (person.aliases ?? []).some((alias) => same(alias, said));

/**
 * A streaming answer read as it comes. `mode` is 'json' once it opens with `{`, 'text' when the model
 * answered prose instead (the caller falls back to plain deltas). An item in the seat's name ends the
 * stream (`cut`): nothing of it or after it is shown, as with seatCut.
 */
export class ItemStream {
  mode: 'unknown' | 'json' | 'text' = 'unknown';
  cut = false;
  private buffer = '';
  private sent: { started: boolean; length: number; ended: boolean }[] = [];

  constructor(
    private readonly people: readonly { id: string; name: string }[],
    private readonly seatName: string,
  ) {}

  /** The answer so far. */
  get text(): string {
    return this.buffer;
  }

  feed(chunk: string): ItemEvent[] {
    this.buffer += chunk;
    if (this.mode === 'unknown') {
      const first = this.buffer.trimStart()[0];
      if (first === undefined) return [];
      this.mode = first === '{' ? 'json' : 'text';
    }
    if (this.mode !== 'json' || this.cut) return [];
    const events: ItemEvent[] = [];
    for (const [index, item] of partialItems(this.buffer).entries()) {
      const state = (this.sent[index] ??= { started: false, length: 0, ended: false });
      const kind = item.fields.kind;
      if (!state.started) {
        const ready = item.closed || (item.has_text && typeof kind === 'string');
        if (!ready) break;
        if (!(STRUCTURED.kinds as readonly string[]).includes(kind ?? '')) {
          // Not one of ours: skipped, shown as nothing.
          state.started = state.ended = true;
          continue;
        }
        const speaker = kind === 'narrate' ? null : (item.fields.speaker ?? null);
        if (speaker !== null && this.seatName !== '' && same(speaker, this.seatName)) {
          this.cut = true;
          break;
        }
        state.started = true;
        events.push({
          type: 'item_start',
          item: {
            index,
            kind: kind as ItemKind,
            speaker,
            speaker_id: speaker === null ? null : (this.people.find((person) => same(person.name, speaker))?.id ?? null),
            target: item.fields.target ?? null,
            manner: item.fields.manner ?? null,
          },
        });
      }
      if (state.ended) continue;
      if (item.text.length > state.length) {
        events.push({ type: 'item_text', index, delta: item.text.slice(state.length) });
        state.length = item.text.length;
      }
      if (item.closed) {
        state.ended = true;
        events.push({ type: 'item_end', index, text: item.text });
      } else break;
    }
    return events;
  }
}

/** One message to save: a speaker's run of items (speaker_name set when they aren't a person yet). */
export interface Run {
  speaker_id: string | null;
  speaker_name: string | null;
  lines: PlayerLine[];
  /** What the checks found in the run's items (outputFlags.ts), null when nothing. */
  flags?: OutputFlag[] | null;
}

/**
 * The finished items as messages, one per run of the same speaker, every item kept as written (the operator,
 * 2026-12-13: nothing a model writes is dropped, cut or rewritten on its own); narrate items are the narrator's. What
 * the checks find in an item (an echo, the table's words, the seat's own doing) is a flag on its run, never a cut;
 * `cut` is always false. A speaker no person matches keeps their name, for the caller to make them a person.
 */
export function structuredRuns(
  items: readonly PartialItem[],
  people: readonly { id: string; name: string; aliases?: readonly string[] }[],
  seatName: string,
  latest = '',
  retold: ReadonlySet<string> = new Set(),
): { runs: Run[]; cut: boolean } {
  const runs: Run[] = [];
  for (const item of items) {
    const fields = { ...item.fields };
    if (!item.closed || !(STRUCTURED.kinds as readonly string[]).includes(fields.kind ?? '')) continue;
    // The table's mark on a roll line read back is never the story's (scen195, 2026-12-13).
    let whole = unmarked(item.text).trim();
    // A speech line written as a beat ("The barrel-armed landlady (to Fennick Quill): "What ...?"" as narration,
    // scen195, 2026-12-13) is that speaker's say; one tagged as the seat stays as written, the model's line, never the
    // seat's (flagged seat_acted below).
    const tagged = TAGGED.exec(whole);
    if (tagged !== null && !(seatName !== '' && same(tagged[1] ?? '', seatName))) {
      whole = (tagged[3] ?? '').trim();
      Object.assign(fields, { kind: 'say', speaker: (tagged[1] ?? '').trim(), target: (tagged[2] ?? '').trim() });
    }
    const kind = fields.kind;
    if (whole === '') continue;
    // A beat that only echoes the person's own latest line, repeats the prompt's instructions or the table's roll
    // line: kept, flagged.
    let found: OutputFlag[] | null = null;
    found = withFlag(found, 'instruction_echo', instructionEcho(whole) ? [whole] : [], seatName);
    found = withFlag(found, 'table_line', rollEcho(whole) ? [whole] : [], seatName);
    const echoed = (kind !== 'say' && latest !== '' && echoOf(whole, latest)) || retold.has(item.text);
    found = withFlag(found, 'retold', echoed ? [whole] : [], seatName);
    const said = kind === 'narrate' ? null : (fields.speaker ?? '').trim() || null;
    if (said !== null && seatName !== '' && same(said, seatName)) found = withFlag(found, 'seat_acted', [whole], seatName);
    // Nor anyone else's line that tells what the seat does ("Fennick Quill slides off the bar ..." credited to the
    // landlady, and Corin's "Fennick Quill looks up at Corin Ashvale. 'We need ...'": scen190, 2026-12-12). The seat's
    // name then a lowercase word: "Fennick Quill, look at this" is spoken to them.
    // Nor one that is the seat's own, by its speech tag ("Fennick Quill (to everyone): ...") or, in a beat that is no
    // speech, its possessive ("Fennick Quill's fingers find the clasp."): scen195, 2026-12-13.
    const seat = seatName.replace(/[.*+?^${}()|[\]\\]/gu, '\\$&');
    const mine = kind === 'say' ? '' : "(?:['\u2019]s)?";
    const ownName = new RegExp(`^(?:\\s*["'“]?${seat}${mine}\\s+[a-z]|\\s*${seat}\\s*[(:])`, 'u');
    if (said !== null && seatName !== '' && !same(said, seatName) && ownName.test(whole))
      found = withFlag(found, 'seat_acted', [whole], seatName);
    // Narration that tells what the seat does by choice (seatCut would have cut there): flagged, kept whole.
    if (said === null && seatName !== '') found = withFlag(found, 'seat_acted', seatSpans(whole, seatName), seatName);
    const text = whole;
    const person = said === null ? undefined : people.find((one) => called(one, said));
    const speakerId = person?.id ?? null;
    const speakerName = said !== null && person === undefined ? said : null;
    const aimed = (fields.target ?? '').trim();
    // A line aimed at its own speaker is said to self (contract player_lines.self; the operator, 2026-12-13).
    const targetName = said !== null && aimed !== '' && same(aimed, said) ? PLAYER_LINES.self : aimed;
    const target = targetName === '' ? undefined : people.find((one) => called(one, targetName));
    const manner = fields.manner ?? null;
    const line: PlayerLine = {
      speaker_id: speakerId,
      kind: said === null ? 'narrate' : (kind as 'say' | 'do'),
      manner:
        kind === 'say'
          ? (PLAYER_LINES.manners as readonly string[]).includes(manner ?? '')
            ? (manner as Manner)
            : 'speak'
          : null,
      target_id: target?.id ?? null,
      target_name: target === undefined && targetName !== '' ? targetName : null,
      text,
    };
    const last = runs.at(-1);
    if (last !== undefined && last.speaker_id === speakerId && last.speaker_name === speakerName) last.lines.push(line);
    else runs.push({ speaker_id: speakerId, speaker_name: speakerName, lines: [line], flags: null });
    const run = runs.at(-1) as Run;
    for (const one of found ?? []) run.flags = withFlag(run.flags ?? null, one.kind, one.spans, seatName);
  }
  return { runs, cut: false };
}

/** A run's saved text: the narrator's prose as paragraphs, anyone else's as their structured lines. */
export function runText(run: Run, people: readonly { id: string; name: string }[]): string {
  if (run.speaker_id === null && run.speaker_name === null) return run.lines.map((line) => line.text).join('\n\n');
  const known = run.speaker_id === null ? [...people, { id: '', name: run.speaker_name ?? '' }] : people;
  return formatPlayerLines(
    run.lines.map((line) => ({ ...line, speaker_id: run.speaker_id ?? '' })),
    known,
  );
}

/**
 * The items' texts that replay the story so far (the operator, 2026-11-22: "Lots of repetition"; voiceGuard.ts
 * replayOf) or restate a line the turn was told: kept and flagged retold by structuredRuns, never dropped.
 */
export function retoldTexts(
  items: readonly PartialItem[],
  earlier: readonly string[],
  told: readonly string[] = [],
): Set<string> {
  return new Set(
    items
      .filter((item) => replayOf(item.fields.kind === 'say' ? `"${item.text}"` : item.text, earlier, told) !== null)
      .map((item) => item.text),
  );
}
