// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The narrator's interludes and the free-text check (the operator, 2026-11-21). The narrator may voice
 * any cast member but the person's seat, only in an interlude: a line `@@Name`, their words and
 * actions, then `@@Narrator`. narrateSegments splits a narration into its parts, so each is saved as
 * its own message credited to who spoke; the seat's name cuts it there. speaksFor and strangerIn are
 * text matches, no model call: prose quoting the seat's dialogue, or a party voice treating another
 * as a stranger, so the caller regenerates once with the span forbidden. Pure, and held to
 * contract/voice-guard-cases.json with ai_chat/VoiceGuard.py.
 */
import { COMBAT_TURN, PLAYER_LINES, PROMPT, STRUCTURED, VOICE_GUARD } from '~/contract';
import { lineSpeaker } from './playerLines';

/** The seat, among the people a line may open with. */
const SEAT = '\u0000seat';

export interface Segment {
  /** The cast member speaking in an interlude, or null for the narrator (or someone not yet a person). */
  speaker_id: string | null;
  /** Someone who isn't a person yet ("The Barkeep"), for the caller to make one; null otherwise. */
  speaker_name: string | null;
  text: string;
}

/** A name as the narrator writes an unnamed NPC's: "The Barkeep", "Captain Rho", "Old Tom". */
const NAMEISH = /^(?:(?:The|A|An)\s+)?[A-Z][A-Za-z'-]*(?:\s+(?:of\s+|the\s+)?[A-Z][A-Za-z'-]*){0,3}$/u;
/** A say line's speaker and its parenthesis: `X (to Y): …`, `X (vox to Y): …`, `X (voxcast): …`. */
const SAY_FORM = /^([^:(\n"“*]{1,40}?)\s*\((?:to\b|vox\b|voxcast)[^)]*\)\s*:/iu;
/**
 * A speaker with stage business: `The Barkeep (emerging from behind the bar with a broom): …` (Zephyrex
 * RPG's build37 run made a person "Broom Man" of it). Any parenthesis but to, vox, voxcast or at.
 */
const STAGED = /^([^:(\n"“*]{1,40}?)\s*\(((?!\s*(?:to|vox|voxcast|at)\b)[^)]*)\)\s*:\s*(.*)$/iu;

const escaped = (text: string): string => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const word = (text: string, needle: string): boolean =>
  needle !== '' && new RegExp(`(^|[^\\p{L}\\p{N}])${escaped(needle)}($|[^\\p{L}\\p{N}])`, 'iu').test(text);
const nameForms = (name: string): string[] => {
  const full = name.trim();
  const first = full.split(/\s+/)[0] ?? '';
  // A title's article is no name: "The Acolyte" is never "The".
  const usable = first.length >= 3 && first !== full && !['the', 'a', 'an'].includes(first.toLowerCase());
  return [full, ...(usable ? [first] : [])].filter((form) => form !== '');
};
const isNamed = (said: string, name: string): boolean =>
  nameForms(name).some((form) => form.toLowerCase() === said.trim().toLowerCase());

/** A one-line's head noun: its first word that isn't small or a stop word ("A thief with…" → thief). */
function headNoun(line: string): string {
  return (
    line
      .toLowerCase()
      .split(/[^\p{L}\p{N}']+/u)
      .find((one) => one.length >= VOICE_GUARD.min_word && !VOICE_GUARD.stop_words.includes(one)) ?? ''
  );
}

/** Where a paragraph first mentions a member: by name, first name, or "the <head noun>"; -1 if never. */
function mentionAt(text: string, member: { name: string; line?: string }): number {
  const forms = [...nameForms(member.name)];
  const head = headNoun(member.line ?? '');
  const at = (pattern: RegExp): number => pattern.exec(text)?.index ?? -1;
  const found = [
    ...forms.map((form) => at(new RegExp(`(?<![\\p{L}\\p{N}])${escaped(form)}(?![\\p{L}\\p{N}])`, 'iu'))),
    ...(head === '' ? [] : [at(new RegExp(`(?<![\\p{L}\\p{N}])the\\s+${escaped(head)}(?![\\p{L}\\p{N}])`, 'iu'))]),
  ].filter((one) => one >= 0);
  return found.length === 0 ? -1 : Math.min(...found);
}

/**
 * The fallback when the narrator writes a cast member in prose (the play-test): in a paragraph with
 * quoted speech, the member it first mentions (by name or as "the <their head noun>") speaks it; from
 * that mention (or the first quote) through the last quote and its trailing attribution is their
 * interlude, and the prose around it stays the narrator's. Null when nobody can be named.
 */
function attributed(
  line: string,
  cast: readonly { id: string; name: string; line?: string }[],
): { before: string; id: string; body: string; after: string } | null {
  const all = sentences(line);
  const quoted = all.map((sentence) => quotes(sentence.text));
  const first = quoted.indexOf(true);
  if (first === -1) return null;
  let last = quoted.lastIndexOf(true);
  // "…?' she hisses." belongs with the speech it attributes.
  while (last + 1 < all.length && /^\p{Ll}/u.test(all[last + 1]?.text ?? '')) last += 1;
  const end = (all[last]?.at ?? 0) + (all[last]?.text.length ?? 0);
  const reach = line.slice(0, end);
  const named = cast
    .map((member) => ({ member, at: mentionAt(reach, member) }))
    .filter((one) => one.at >= 0)
    .sort((a, b) => a.at - b.at)[0];
  if (named === undefined) return null;
  const startIndex = Math.min(
    first,
    all.findIndex((sentence) => sentence.at + sentence.text.length > named.at),
  );
  const start = all[startIndex]?.at ?? 0;
  return { before: line.slice(0, start), id: named.member.id, body: line.slice(start, end), after: line.slice(end) };
}

/** A narration's parts in order: the narrator's and each interlude's, the seat's name cutting it there. */
export function narrateSegments(
  text: string,
  cast: readonly { id: string; name: string; line?: string }[],
  seat: string,
): Segment[] {
  const parts: { speaker_id: string | null; speaker_name: string | null; lines: string[] }[] = [];
  const push = (who: string | null, line: string, name: string | null = null): void => {
    const last = parts.at(-1);
    if (last !== undefined && last.speaker_id === who && last.speaker_name === name) last.lines.push(line);
    else parts.push({ speaker_id: who, speaker_name: name, lines: [line] });
  };
  // Someone the narrator voices who isn't a person yet (the play-test's barkeep): not the narrator.
  const stranger = (said: string): string | null => {
    const name = said.trim();
    return NAMEISH.test(name) && name.toLowerCase() !== PLAYER_LINES.narrator.toLowerCase() ? name : null;
  };
  const leads = (line: string, name: string): boolean =>
    nameForms(name).some((form) => new RegExp(`^\\*\\s*${escaped(form)}($|[^\\p{L}\\p{N}])`, 'iu').test(line));
  const isSeat = (said: string): boolean => seat.trim() !== '' && isNamed(said, seat);
  let speaker: string | null = null;
  // A cogitator or data-slate's screen ([screen]…[/screen]) is the narrator's, line for line: its
  // "CONTRABAND:" or "WARNING:" rows are never speakers (the operator's 40k transcript, 2026-11-23).
  let onScreen = false;
  for (const line of text.split('\n')) {
    const trimmed = line.trim();
    if (/^\[screen\b/i.test(trimmed)) onScreen = true;
    if (onScreen) {
      push(null, trimmed);
      if (/\[\/screen\]/i.test(trimmed)) onScreen = false;
      continue;
    }
    if (trimmed.startsWith(PROMPT.interlude_mark)) {
      const said = trimmed.slice(PROMPT.interlude_mark.length).trim();
      if (isSeat(said)) break;
      speaker = cast.find((member) => isNamed(said, member.name))?.id ?? null;
      continue;
    }
    // Structured lines (playerLines.ts): "Narrator: …" is the narrator's; a line opening with a cast
    // member's name is theirs; one opening with the seat's cuts the narration there.
    const narrated = new RegExp(`^${PLAYER_LINES.narrator}:\\s*`, 'iu').exec(trimmed);
    if (narrated !== null) {
      push(null, trimmed.slice(narrated[0].length));
      continue;
    }
    // The play-test: a line in a cast member's name ("The Acolyte: …" or "*The Acolyte …") is theirs too,
    // for that line; the seat's name cuts the narration there.
    // Stage business in the parenthesis is that speaker's action, on its own line before their words.
    const staged = STAGED.exec(trimmed);
    const tagged: readonly (string | undefined)[] | null =
      staged !== null ? [trimmed, (staged[1] ?? '').trim(), staged[3]] : /^([^:\n]{1,60}):\s*(.*)$/u.exec(trimmed);
    const business =
      staged === null ? '' : `${(staged[1] ?? '').trim()} ${(staged[2] ?? '').trim().replace(/[.!?]?$/u, '.')}`;
    if (tagged !== null && (isSeat(tagged[1] ?? '') || cast.some((member) => isNamed(tagged[1] ?? '', member.name)))) {
      if (isSeat(tagged[1] ?? '')) break;
      const who = cast.find((member) => isNamed(tagged[1] ?? '', member.name))?.id ?? null;
      if (business !== '') push(who, business);
      push(who, tagged[2] ?? '');
      continue;
    }
    if (tagged !== null && stranger(tagged[1] ?? '') !== null) {
      if (business !== '') push(null, business, stranger(tagged[1] ?? ''));
      push(null, tagged[2] ?? '', stranger(tagged[1] ?? ''));
      continue;
    }
    if (trimmed.startsWith('*')) {
      if (seat.trim() !== '' && leads(trimmed, seat)) break;
      const actor = cast.find((member) => leads(trimmed, member.name));
      if (actor !== undefined) {
        push(actor.id, line);
        continue;
      }
    }
    const opener = lineSpeaker(trimmed, [...cast, ...(seat.trim() === '' ? [] : [{ id: SEAT, name: seat }])]);
    if (opener === SEAT) break;
    if (opener !== null) {
      push(opener, line);
      continue;
    }
    const sayer = SAY_FORM.exec(trimmed);
    if (sayer !== null && stranger(sayer[1] ?? '') !== null) {
      push(null, line, stranger(sayer[1] ?? ''));
      continue;
    }
    if (speaker === null) {
      const split = attributed(line, cast);
      if (split !== null) {
        if (split.before.trim() !== '') push(null, split.before);
        push(split.id, split.body);
        if (split.after.trim() !== '') push(null, split.after);
        continue;
      }
    }
    push(speaker, line);
  }
  const segments: Segment[] = [];
  for (const part of parts) {
    const body = part.lines.join('\n').trim();
    if (body === '') continue;
    const last = segments.at(-1);
    if (last !== undefined && last.speaker_id === part.speaker_id && last.speaker_name === part.speaker_name)
      last.text = `${last.text}\n\n${body}`;
    else segments.push({ speaker_id: part.speaker_id, speaker_name: part.speaker_name, text: body });
  }
  return segments;
}

/** A text's sentences, each with where it starts: split at . ! ? (and a closing quote) before a space, and at line ends. */
function sentences(text: string): { at: number; text: string }[] {
  const found: { at: number; text: string }[] = [];
  let offset = 0;
  for (const line of text.split('\n')) {
    for (const match of line.matchAll(/[^.!?]*(?:[.!?]+["”’']?(?=\s|$))?/gu)) {
      const body = match[0].trim();
      if (body !== '')
        found.push({ at: offset + match.index + (match[0].length - match[0].trimStart().length), text: body });
    }
    offset += line.length + 1;
  }
  return found;
}

const quotes = (sentence: string): boolean => /["“”‘’]|(^|\s)'/u.test(sentence);

/** Whether a sentence names someone: by name, first name, or enough words of their one-line descriptor. */
function names(sentence: string, ref: { name: string; line: string }): boolean {
  if (nameForms(ref.name).some((form) => word(sentence, form))) return true;
  const words = [
    ...new Set(
      ref.line
        .toLowerCase()
        .split(/[^\p{L}\p{N}']+/u)
        .filter((one) => one.length >= VOICE_GUARD.min_word && !VOICE_GUARD.stop_words.includes(one)),
    ),
  ];
  return words.filter((one) => word(sentence, one)).length >= VOICE_GUARD.descriptor_words;
}

/** The first sentence that quotes dialogue and names one of `refs` (the seat), with where to cut; or null. */
export function speaksFor(
  text: string,
  refs: readonly { name: string; line: string }[],
): { at: number; span: string } | null {
  const all = sentences(text);
  for (const [index, sentence] of all.entries()) {
    if (!refs.some((ref) => names(sentence.text, ref))) continue;
    if (quotes(sentence.text)) return { at: sentence.at, span: sentence.text };
    // "The woman with the brass hand laughed." then "'I'm looking for my cell.'": the line is hers.
    const next = all[index + 1];
    if (next !== undefined && /^["“‘']/u.test(next.text)) return { at: sentence.at, span: `${sentence.text} ${next.text}` };
  }
  return null;
}

/** The first sentence where a party voice treats someone as a stranger; or null. */
export function strangerIn(text: string): { at: number; span: string } | null {
  const hit = sentences(text).find((sentence) =>
    VOICE_GUARD.stranger_phrases.some((phrase) => sentence.text.toLowerCase().includes(phrase)),
  );
  return hit === undefined ? null : { at: hit.at, span: hit.text };
}

/** The first sentence that breaks character (an apology, "let me continue", the narrative…); or null. */
export function metaBreak(text: string): { at: number; span: string } | null {
  const hit = sentences(text).find((sentence) =>
    VOICE_GUARD.meta_phrases.some((phrase) => sentence.text.toLowerCase().includes(phrase)),
  );
  return hit === undefined ? null : { at: hit.at, span: hit.text };
}

const closes = (text: string, mark: string): boolean => text.endsWith(mark) && text.split(mark).length % 2 === 1;

/**
 * A reply trimmed back to its last complete sentence or line (the play-test: "Something's wrong with
 * the—" was saved cut off). Whole when it already ends complete; '' when nothing in it is.
 */
export function completeText(text: string): string {
  const trimmed = text.trimEnd();
  if (trimmed === '') return '';
  if (/[.!?…]["”’'*)\]]*$/u.test(trimmed) || closes(trimmed, '*') || closes(trimmed, '"')) return trimmed;
  let end = -1;
  for (const match of trimmed.matchAll(/[.!?…]["”’'*)\]]*(?=\s)/gu)) end = match.index + match[0].length;
  const line = trimmed.lastIndexOf('\n');
  const cut = Math.max(end, line);
  return cut <= 0 ? '' : trimmed.slice(0, cut).trimEnd();
}

/**
 * A reply without em dashes (the operator: "heavy em dash discouragement"), no model call: one that
 * breaks a line off becomes an ellipsis, one before a new sentence a full stop, any other a comma;
 * "--" counts as one too.
 */
export function plainDashes(text: string): string {
  return text
    .replace(/[ \t]*(?:—|--)(?=["”’'*)]|[ \t]*(?:\n|$))/gu, '...')
    .replace(/[ \t]*(?:—|--)[ \t]*(?=["“‘']?[A-Z])/gu, '. ')
    .replace(/[ \t]*(?:—|--)[ \t]*/gu, ', ');
}

/**
 * A narration cut before its first sentence that acts or speaks for the person's seat (the operator: "an entire
 * novel including both acting and speaking for my character"), no model call: a sentence whose subject
 * is the seat (its name, its first name, or "you") followed by a verb other than one of perceiving
 * ("You see…" stays). The text before it is kept.
 */
export function seatCut(text: string, seat: string): string {
  const names = [...nameForms(seat), 'you'].filter((name) => name !== '').sort((a, b) => b.length - a.length);
  if (seat.trim() === '') return text;
  const subject = new RegExp(
    `^(?:${PLAYER_LINES.narrator}:\\s*)?["“*]?(?:${names.map(escaped).join('|')})\\s+(\\p{Ll}[\\p{L}']*)`,
    'iu',
  );
  // The seat acting inside a clause too (the operator's Missing Merchant, 2026-12-11: "The fog swallows the Halloway
  // house as you descend the front steps." walked the party out of the scene).
  const clause = new RegExp(
    `\\b(?:as|while|when|once|after|before|until)\\s+(?:${names.map(escaped).join('|')})\\s+(\\p{Ll}[\\p{L}']*)`,
    'iu',
  );
  // The seat's own speech, tagged as the cast's is ("Fennick Quill (to everyone): ...", scen185's Tavern Start).
  const tagged = new RegExp(
    `^(?:${PLAYER_LINES.narrator}:\\s*)?(?:${names.map(escaped).join('|')})\\s*(?:\\([^)]*\\))?\\s*:`,
    'iu',
  );
  for (const sentence of sentences(text)) {
    if (tagged.test(sentence.text)) return text.slice(0, sentence.at).trimEnd();
    const opening = subject.exec(sentence.text);
    const hit = opening ?? clause.exec(sentence.text);
    if (hit === null) continue;
    const verb = (hit[1] ?? '').toLowerCase();
    if (VOICE_GUARD.seat_perception.includes(verb) || !/^\p{Ll}/u.test(hit[1] ?? '')) continue;
    // Inside a clause, the party arriving where the seat's own line went is timing (contract $seat_arrival).
    if (opening === null && VOICE_GUARD.seat_arrival.includes(verb)) continue;
    return text.slice(0, sentence.at).trimEnd();
  }
  return text;
}

const trigrams = (text: string): Set<string> => {
  const words = text.toLowerCase().match(/[\p{L}\p{N}']+/gu) ?? [];
  return new Set(words.slice(2).map((word, index) => `${words[index]} ${words[index + 1]} ${word}`));
};

/** Words alone, lower case, one space apart: what "said word for word" compares. */
const bare = (text: string): string => (text.toLowerCase().match(/[\p{L}\p{N}']+/gu) ?? []).join(' ');

/**
 * Whether a paragraph is only a line the turn was told, word for word, its markup aside: the line alone, or after a
 * label of its own words ("Sister Maelis Varn _Sister Maelis Varn holds._").
 */
/** Whether a paragraph is only the VTT's own hold line ("Ysolde Varrin holds."), its markup aside (VoiceGuard._hold_form). */
function holdForm(paragraph: string): boolean {
  const ending = COMBAT_TURN.hold_told;
  const said = paragraph.replace(/[_*]/gu, '').trim();
  // A named person only ("The rope holds." is the story's): each word capitalised, as the VTT writes a name.
  return (
    said.endsWith(ending) &&
    /^\p{Lu}[\p{L}\p{N}_'\u2019-]*(?:\s+(?:\p{Lu}[\p{L}\p{N}_'\u2019-]*|of|the))*$/u.test(said.slice(0, -ending.length))
  );
}

function restates(paragraph: string, told: readonly string[]): boolean {
  const said = bare(paragraph);
  // Or after a speaker's label of any words ("The wet-cloaked rivermen: Three of Ysolde's smugglers, ..." with their
  // cast description whole: scen188, 2026-12-12).
  const label = /^\s*[^:\n]{1,60}:\s+/u.exec(paragraph);
  const unlabelled = label === null ? '' : bare(paragraph.slice(label[0].length));
  return told.some((line) => {
    const words = bare(line);
    if (words === '' || said === '') return false;
    if (said === words || (unlabelled !== '' && unlabelled === words)) return true;
    if (!said.endsWith(` ${words}`)) return false;
    const own = new Set(words.split(' '));
    return said
      .slice(0, -words.length - 1)
      .split(' ')
      .every((word) => own.has(word));
  });
}

/**
 * What a reply retells of the story so far (the operator, 2026-11-22: "Lots of repetition"), no model
 * call. The story is the last window_chars of `earlier` (oldest first), however many lines that is.
 * A paragraph (line) with min_trigrams or more, mostly in it by word trigrams, is a replay; so is a
 * quoted line of quote_words or more said word for word before. Every span, for one regeneration
 * (forbid.spans); `at` and `span` are the first. Null when nothing is retold.
 *
 * `told`: lines the turn was given that are no one's to say (the VTT's results, each person's line in the cast), of
 * any length, restated whole (run100's chaos-corin, chat c4db49d3: "Sister Maelis Varn _Sister Maelis Varn holds._"
 * after the VTT's "Sister Maelis Varn holds.", and the landlady's cast line saved as her speech).
 */
export function replayOf(
  text: string,
  earlier: readonly string[],
  told: readonly string[] = [],
): { at: number; span: string; spans: string[] } | null {
  const { threshold, window_chars, min_trigrams, quote_words } = VOICE_GUARD.replay;
  const kept: string[] = [];
  let size = 0;
  for (const line of [...earlier].reverse()) {
    if (size >= window_chars) break;
    kept.unshift(line);
    size += line.length + 1;
  }
  const story = kept.join('\n');
  const old = trigrams(story);
  const spoken = ` ${bare(story)} `;
  const found: { at: number; span: string }[] = [];
  let offset = 0;
  for (const line of text.split('\n')) {
    const paragraph = line.trim();
    const fresh = trigrams(paragraph);
    if (
      (fresh.size >= min_trigrams && [...fresh].filter((one) => old.has(one)).length / fresh.size >= threshold) ||
      restates(paragraph, told) ||
      holdForm(paragraph)
    )
      found.push({ at: offset + line.indexOf(paragraph), span: paragraph });
    else
      for (const quote of line.matchAll(/["“]([^"”]+)["”]/gu)) {
        const words = bare(quote[1] ?? '');
        if (words.split(' ').length >= quote_words && spoken.includes(` ${words} `))
          found.push({ at: offset + quote.index, span: (quote[1] ?? '').trim() });
      }
    offset += line.length + 1;
  }
  const first = found[0];
  return first === undefined ? null : { at: first.at, span: first.span, spans: found.map((one) => one.span) };
}

/**
 * Where a runaway story stream stops (the operator, 2026-11-22: with no token cap a narration ran on):
 * the blank line that ends the runaway.paragraphs-th paragraph, once anything follows it, so the stop is
 * never mid-sentence. -1 while it is within the limit.
 */
export function paragraphCut(text: string): number {
  let count = 0;
  let cut = -1;
  let start = 0;
  const voiced = new RegExp(VOICE_GUARD.runaway.voiced_line, 'u');
  for (const gap of text.matchAll(/\n[ \t]*\n\s*/gu)) {
    const paragraph = text.slice(start, gap.index).trim();
    start = gap.index + gap[0].length;
    if (text.slice(0, gap.index).trim() === '') continue;
    // A voiced line is the format's, never the story running on (contract voice_guard.runaway.$voiced_line).
    if (!voiced.test(paragraph)) count += 1;
    if (count >= VOICE_GUARD.runaway.paragraphs && gap.index + gap[0].length < text.length) {
      cut = gap.index;
      break;
    }
  }
  const repeat = repeatCut(text);
  return repeat >= 0 && (cut < 0 || repeat < cut) ? repeat : cut;
}

/**
 * Where a looping stream stops (scen177's goblin-ambush, 2026-12-11: one roll line 880 times in one reply): the line
 * break before a whole line that says one of the reply's own lines again, word for word, once that line is complete;
 * -1 while none does.
 */
export function repeatCut(text: string): number {
  const seen = new Set<string>();
  let start = 0;
  for (const end of [...text.matchAll(/\n/gu)].map((match) => match.index)) {
    const said = bare(text.slice(start, end).replace(/[_*]/gu, ' '));
    if (said !== '' && said.split(' ').length >= VOICE_GUARD.runaway.repeat_words) {
      if (seen.has(said)) return Math.max(start - 1, 0);
      seen.add(said);
    }
    start = end + 1;
  }
  return -1;
}

/**
 * Whether a reply's text only echoes the person's latest line (the operator's play-test: "You squats over
 * the hearth and shits on it" for their own Do): echo_overlap or more of its word trigrams are the line's.
 */
export function echoOf(text: string, line: string): boolean {
  const said = trigrams(text);
  if (said.size === 0) return false;
  const theirs = trigrams(line);
  return [...said].filter((one) => theirs.has(one)).length / said.size >= STRUCTURED.echo_overlap;
}

/**
 * Whether a beat only repeats one of the prompt's own instructions (contract structured.$instruction_echo; run105e,
 * 2026-12-08: roll_told saved word for word as narration): echo_overlap or more of its word trigrams are an
 * instruction's, its placeholders left out. Twin of VoiceGuard.py's instruction_echo.
 */
export function instructionEcho(text: string): boolean {
  const said = trigrams(text);
  if (said.size === 0) return false;
  const prompts = PROMPT as unknown as Record<string, unknown>;
  return STRUCTURED.instruction_echo.some((key) => {
    const told = trigrams(String(prompts[key] ?? '').replace(/\{\{[^}]*\}\}/gu, ' '));
    return told.size > 0 && [...said].filter((one) => told.has(one)).length / said.size >= STRUCTURED.echo_overlap;
  });
}

// Twins of VoiceGuard.py's roll-line patterns (scen195, 2026-12-13: the client kept six stakes lines read back as
// characters' lines, "[Roll] Mags Thornbury tries to coax the stalled engine back to life: ...", which the server's
// roll_echo would have dropped).
const ROLL_LABEL = String.raw`(?:[\w'\u2019.-]+ )*[\w'\u2019.-]+: [A-Z][\w' ]*?(?: \([a-z ]+\))?(?:, with (?:advantage|disadvantage))?\.`;
const ROLL_RESULT = String.raw`Rolled \d+(?: \(\d+ on the die\))? against \d+: (?:succeeds|fails)[^.\n]*\.`;
const STAKES = String.raw`[^\n]*? tries to [^\n]*?: [^\n]*?\. Success(?: \(\d+ or more\))?: [^\n]*? Failure: [^\n]*`;
const ROLL_LABEL_ALONE = String.raw`(?:[\w'\u2019.-]+ )*[\w'\u2019.-]+: [A-Z][\w' ]*? \([a-z ]+\)(?:, with (?:advantage|disadvantage))?\.`;
// A grapple or shove is used on someone, never cast (combat.ts attackStakesLine, scen203).
const ATTACK_STAKES = String.raw`[^\n]*? (?:attacks [^\n]*? with|casts [^\n]*? at|uses [^\n]*? on) [^\n]*?\. To (?:hit|save): [^\n]*`;
const ROUND = String.raw`(?:[^\n.]+? holds\.\s*)?[^\n.]+? has not acted yet this round\.`;
// The stakes split into parts, each its own line (scen198's Mags Thornbury: "[Roll] Fennick Quill tries to scramble
// away ...: Athletics (medium), DC 15.", then "Success (15 or more): ..." and "Failure: ..." as three lines of hers).
const STAKES_PART = String.raw`(?:[^\n]*? tries to [^\n]*?: [A-Z][\w' ]*?(?: \([a-z -]+\))?(?:, with (?:advantage|disadvantage))?, DC \d+\.|(?:Success(?: \(\d+ or more\))?|Failure|A natural (?:1|20)|A roll of (?:1|100)): [^\n]*)`;
// Said under a speaker's name, in quotes, as a structured line ('Mags Thornbury (to everyone): "Failure: ..."').
const SAID = String.raw`(?:[^\n:"]+?(?: \([^)\n]*\))?: )?"?`;
const ROLL_ECHO = new RegExp(
  String.raw`^\s*${SAID}(?:\[Roll\]\s*)?(?:${ROLL_LABEL}\s*${ROLL_RESULT}|${ROLL_LABEL_ALONE}|${ROLL_RESULT}|${STAKES}|${STAKES_PART}|${ATTACK_STAKES}|${ROUND})(?: As stated: [^\n]*)?"?\s*$`,
  'u',
);

/** Whether a beat only repeats a roll line, whole or split. Twin of VoiceGuard.py's roll_echo. */
export function rollEcho(text: string): boolean {
  return text.trim() !== '' && ROLL_ECHO.test(text);
}

/** The text without the table's mark (prompt.roll_mark) at a line's start. Twin of VoiceGuard.py's unmarked. */
export function unmarked(text: string): string {
  return text.replace(/^[ \t]*\[Roll\][ \t]*/gmu, '');
}

/**
 * A story line's text without the table's own words: the mark off, every line that only repeats a roll, its stated
 * outcomes or a hold dropped. The store's rule for every character and narrator line. Twin of VoiceGuard.py's
 * without_table_lines (the operator, 2026-12-13: these mistakes must be impossible, not caught path by path).
 */
export function withoutTableLines(text: string): string {
  return unmarked(text)
    .split('\n')
    .filter((line) => line.trim() === '' || !rollEcho(line))
    .join('\n')
    .trim();
}
