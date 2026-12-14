// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Every action of a present person is an action line, in present tense, with them as its subject: by
 * construction, never left to a model (the operator, 2026-11-24: "She rose from her seat without proper
 * tense/phrasing and without an action block."). The lite twin of the server's ActionLines.py, held to the
 * same contract/action-cases.json.
 *
 * After the formatter: a narration sentence whose subject is a present person (by name, or a subject pronoun
 * meaning the nearest one named before it) becomes that person's action line; an action line's own subject
 * is taken off (the stored form puts the actor's name first) and its first verb put in the present. A sentence
 * opening on a present person's possessive ("Delphine Halloway's spine stiffens", "Her gaze sweeps across the
 * room") is their action too, kept as `'s spine stiffens` (stored `Delphine Halloway's spine stiffens`):
 * build60's live run, 2026-11-24, "she set down her cup and it wasn't action tagged". A pronoun means the
 * nearest person named whose own pronoun doesn't say otherwise.
 */
import { ACTION_LINES } from '~/contract';
import { bareSpeech, formatPlayerLines, parsePlayerLines } from './playerLines';

export interface ActionPerson {
  id: string;
  name: string;
  aliases?: readonly string[] | null;
  /** Their own pronoun (he, she, they), when it's known. */
  pronoun?: string | null;
  /** What's said of them: its pronouns give theirs when `pronoun` doesn't. */
  description?: string | null;
  summary?: string | null;
}

export interface ActionLine {
  kind: 'say' | 'do' | 'narrate';
  manner: string | null;
  target_id: string | null;
  target_name: string | null;
  text: string;
}

export interface ActionRun {
  speaker_id: string | null;
  speaker_name: string | null;
  lines: ActionLine[];
}

type Placed = ActionLine & { speaker_id: string | null };

// A sentence ends at . ! or ?, or one with a closing quote after it, before the next one opens.
const BOUNDARY = /(?<=[.!?]["”]?)\s+(?=["“(A-Z])/g;
const QUOTED = /["“]([^"”]*)["”]?/g;
const ABBREVIATIONS: readonly string[] = ACTION_LINES.abbreviations;

/** Whether a text leaves a quote open: an odd count of straight quotes, or more opening curly ones. */
function openQuote(text: string): boolean {
  return (text.split('"').length - 1) % 2 === 1 || text.split('“').length > text.split('”').length;
}

/**
 * The runs with a quote the formatter cut across lines made whole again: a line that leaves a quote open takes in
 * the lines after it up to the one that closes it (the operator, 2026-11-25, chat d219ba90: "Quotes in this last
 * turn are all mangled": Inspector Mira Kettle's "...what our Mrs. Halloway here" | "does know. ...?\"" saved as
 * her line and a narrator's).
 */
export function quotesWhole(runs: readonly ActionRun[]): ActionRun[] {
  const out: ActionRun[] = [];
  let held: ActionLine | null = null;
  for (const run of runs) {
    const kept: ActionLine[] = [];
    for (const given of run.lines) {
      // A say line's own quotes are taken off once ("\"The watch report says...\"\"", chat d219ba90 05:33): they
      // never leave a quote open.
      const line = given.kind === 'say' ? { ...given, text: bareSpeech(given.text) } : given;
      const text = line.text.trim();
      if (held !== null) {
        // A say line is quoted already: with no quote of its own, it ends the open one (Bram Holloway's "Silas
        // Marr? His" | partner | "?", chat d219ba90 05:26).
        const closes = line.kind === 'say' && !/["“”]/u.test(text);
        const joined = text + (closes ? '"' : '');
        const gap = /^[?.!,;:…"”]/u.test(joined) ? '' : ' ';
        held.text = `${held.text}${gap}${joined}`.trim();
        if (closes || openQuote(text)) held = null;
        continue;
      }
      const copy = { ...line };
      kept.push(copy);
      if (openQuote(text)) held = copy;
    }
    if (kept.length > 0) out.push({ ...run, lines: kept });
  }
  return out;
}
const VOWELS = 'aeiou';
// A screen block (`[screen: Title]` ... `[/screen]`) is shown as written, a line of it each (build60's live run,
// 2026-11-24, chat d219ba90: the Watch Report's lines split into sentences and joined into one paragraph).
const SCREEN_OPEN = /\[screen(?::[^\]\n]*)?\]/i;
const SCREEN_OPEN_ALL = /\[screen(?::[^\]\n]*)?\]/gi;
const SCREEN_CLOSE = /\[\/screen\]/i;
const IRREGULAR: Readonly<Record<string, string>> = ACTION_LINES.irregular;
/** Irregular past participles as the present (contract action_lines.participles). */
const PARTICIPLES: Readonly<Record<string, string>> = ACTION_LINES.participles;
const TITLES: readonly string[] = ACTION_LINES.titles;
const PRONOUNS: readonly string[] = ACTION_LINES.subject_pronouns;
const WORLD_OPENERS: readonly string[] = ACTION_LINES.world_openers;
const POSSESSIVE_OPENERS: Readonly<Record<string, string>> = ACTION_LINES.possessive_openers;
const PRONOUN_WORDS: Readonly<Record<string, readonly string[]>> = ACTION_LINES.pronoun_words;
const PART_NOUNS: readonly string[] = ACTION_LINES.part_nouns;
const SECOND_PERSON: readonly string[] = ACTION_LINES.second_person;

/**
 * Whether what a possessive owns is part of the person (contract action_lines.part_nouns, within its first three
 * words: "weathered face", "gaze"), not a thing of theirs ("name is written", "signature"): the operator,
 * 2026-11-25, chat d219ba90, "Captain Vessa Doyle's name is written..." saved as her action.
 */
function bodily(words: string): boolean {
  return (words.toLowerCase().match(/[a-z']+/g) ?? []).slice(0, 3).some((word) => PART_NOUNS.includes(word));
}

/**
 * Whether a sentence opens on "you": the seat's perception ("You lean closer."), narration, never a person's action
 * (chat d219ba90, 05:07, saved under Captain Vessa Doyle's name).
 */
export function secondPerson(sentence: string): boolean {
  const word = /^\W*([\w']+)/u.exec(sentence)?.[1]?.toLowerCase() ?? '';
  return SECOND_PERSON.includes(word);
}

const escape = (text: string): string => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
/**
 * A text's sentences, never split inside quoted speech (live run, build58: Hesk's "...what they owe. That
 * miller's got himself into..." split at "That", a world opener, and half his speech went to the narrator).
 */
/**
 * The runs with a line that is a structured line already read as one, never wrapped in another head (the operator,
 * 2026-11-25, chat d219ba90 05:26, "More mangled quotes": a say line `Delphine Halloway (to Inspector Mira Kettle):
 * "Marr."` saved as Delphine Halloway (to everyone): "Delphine Halloway (to ...): "Marr.""). A say line opening on a
 * present person's head (`Name (to X): ...`, `Name: ...`) or on their name and an act with a quote after it (`Name
 * straightens up... "..."`) is that person's line or lines; each is a run of its own.
 */
const NOT_ACTS: readonly string[] = ACTION_LINES.not_acts;

/**
 * Whether what follows a name in a say text is that person acting, a third-person verb ("clutches her hands", "trails
 * off"; the operator, 2026-11-25, chat d219ba90 05:53: "We've got actions tagged as speech now"), not words about
 * them ("is my name", "has gone").
 */
function acts(rest: string): boolean {
  const word = /^\s+([a-z]+)\b/u.exec(rest)?.[1];
  if (word === undefined || NOT_ACTS.includes(word)) return false;
  return word.endsWith('s') || Object.values(IRREGULAR).includes(word);
}

export function reheaded(runs: readonly ActionRun[], people: readonly ActionPerson[]): ActionRun[] {
  const known = people.filter((one) => one.name.trim() !== '').map((one) => ({ id: one.id, name: one.name }));
  const names = new Map(known.map((one) => [one.id, one.name]));
  const out: (ActionRun & { from: ActionRun | null })[] = [];
  for (const run of runs) {
    for (const line of run.lines) {
      const text = line.text.trim();
      const opened = [...known]
        .sort((a, b) => b.name.length - a.name.length)
        .find((one) => {
          if (line.kind !== 'say' || !text.startsWith(one.name)) return false;
          const rest = text.slice(one.name.length);
          return /^\s*(\([^)]*\)\s*)?:/u.test(rest) || (/^\s+[a-z]/u.test(rest) && /["“]/u.test(text)) || acts(rest);
        });
      const items = opened === undefined ? [] : parsePlayerLines(text, known);
      if (items.length === 0) {
        const last = out.at(-1);
        if (last !== undefined && last.speaker_id === run.speaker_id && last.from === run) last.lines.push({ ...line });
        else out.push({ ...run, lines: [{ ...line }], from: run });
        continue;
      }
      for (const item of items) {
        const speaker = item.speaker_id === null || item.speaker_id === '' ? null : item.speaker_id;
        const read: ActionLine = {
          kind: item.kind,
          manner: item.manner,
          target_id: item.target_id,
          target_name: item.target_name,
          text: item.text,
        };
        out.push({
          speaker_id: speaker,
          speaker_name: speaker === null ? null : (names.get(speaker) ?? null),
          lines: [read],
          from: null,
        });
      }
    }
  }
  return out.map((run) => ({ speaker_id: run.speaker_id, speaker_name: run.speaker_name, lines: run.lines }));
}

export function sentences(text: string): string[] {
  const found: string[] = [];
  let start = 0;
  for (const boundary of text.matchAll(BOUNDARY)) {
    const head = text.slice(0, boundary.index);
    if (openQuote(head)) continue;
    // Never after an abbreviation ("our Mrs. Halloway", chat d219ba90, 2026-11-25).
    const last = /([\w.]+)\.["”]?$/u.exec(head)?.[1]?.toLowerCase();
    if (last !== undefined && ABBREVIATIONS.includes(last)) continue;
    found.push(text.slice(start, boundary.index));
    start = boundary.index + boundary[0].length;
  }
  found.push(text.slice(start));
  return found.filter((one) => one.trim() !== '');
}

/**
 * A narrator text's pieces in order, each [on a screen, text]: its prose, and a screen block's lines one each,
 * its tags each a line of their own; and whether a block is still open at its end (the formatter gives a block
 * one item per line).
 */
export function screenApart(text: string, open = false): [Array<[boolean, string]>, boolean] {
  const pieces: Array<[boolean, string]> = [];
  let rest = text;
  let inside = open;
  while (rest.trim() !== '') {
    if (inside) {
      const close = SCREEN_CLOSE.exec(rest);
      const body = (close === null ? rest : rest.slice(0, close.index)).replace(SCREEN_OPEN_ALL, (tag) => `${tag}\n`);
      for (const one of body.split('\n')) if (one.trim() !== '') pieces.push([true, one.trim()]);
      if (close === null) return [pieces, true];
      pieces.push([true, close[0]]);
      inside = false;
      rest = rest.slice(close.index + close[0].length);
      continue;
    }
    const found = SCREEN_OPEN.exec(rest);
    if (found === null) {
      pieces.push([false, rest.trim()]);
      break;
    }
    if (rest.slice(0, found.index).trim() !== '') pieces.push([false, rest.slice(0, found.index).trim()]);
    inside = true;
    rest = rest.slice(found.index);
  }
  return [pieces, inside];
}

/**
 * A past-tense verb in the present, third person ("rose" rises, "walked" walks, "nodded" nods); a verb
 * already in the present, or not a verb it knows, as it is.
 */
export function present(verb: string): string {
  const word = verb.toLowerCase();
  let found: string;
  if (Object.hasOwn(IRREGULAR, word)) {
    found = IRREGULAR[word] ?? word;
  } else if (word.length > 3 && word.endsWith('ied')) {
    found = `${word.slice(0, -3)}ies`;
  } else if (word.length > 3 && word.endsWith('ed')) {
    let base = word.slice(0, -2);
    const last = base.at(-1) ?? '';
    if (base.length > 2 && last === base.at(-2) && !`ls${VOWELS}`.includes(last)) {
      base = base.slice(0, -1); // nodded: nod
    } else if (syllables(base) === 1 && cvc(base)) {
      base += 'e'; // smiled: smile; hoped: hope
    }
    found = base + (['s', 'sh', 'ch', 'x', 'z', 'o'].some((end) => base.endsWith(end)) ? 'es' : 's');
  } else {
    return verb;
  }
  const first = verb.slice(0, 1);
  return first !== '' && first === first.toUpperCase() && first !== first.toLowerCase()
    ? found.slice(0, 1).toUpperCase() + found.slice(1)
    : found;
}

function syllables(word: string): number {
  return (word.match(/[aeiouy]+/g) ?? []).length;
}

function cvc(word: string): boolean {
  const [a, b, c] = [word.at(-3) ?? '', word.at(-2) ?? '', word.at(-1) ?? ''];
  return word.length >= 3 && !`${VOWELS}wxy`.includes(c) && VOWELS.includes(b) && !VOWELS.includes(a);
}

/**
 * What a person may be called besides their whole name: their first name and their last, never a title
 * ("Old Hesk" is Hesk, never Old; "Inspector Mira Kettle" is Mira or Kettle).
 */
export function shortNames(name: string): string[] {
  const all = name.split(/\s+/).filter((word) => word !== '');
  if (all.length <= 1) return [];
  // Never a title ("Old Hesk" is Hesk) nor a possessive ("The Boy's Father" is never "Boy's": that's the boy's).
  const words = all.filter((word) => !TITLES.includes(word.toLowerCase()) && !/['\u2019]s$/iu.test(word));
  return [...new Set([...words.slice(0, 1), ...words.slice(-1)])];
}

/**
 * A person's own pronoun: the one they carry (`pronoun`), else the one their description uses most (contract
 * action_lines.pronoun_words); null when neither says.
 */
export function pronounOf(person: ActionPerson | undefined): string | null {
  if (person === undefined) return null;
  if (person.pronoun != null && PRONOUNS.includes(person.pronoun)) return person.pronoun;
  const words = (person.description ?? person.summary ?? '').toLowerCase().match(/[a-z]+/g) ?? [];
  const ranked = Object.entries(PRONOUN_WORDS)
    .map(([pronoun, forms]): [string, number] => [pronoun, words.filter((word) => forms.includes(word)).length])
    .sort((a, b) => b[1] - a[1]);
  const [top, next] = ranked;
  if (top === undefined || top[1] === 0 || (next !== undefined && next[1] === top[1])) return null;
  return top[0];
}

/**
 * Who a pronoun means: the nearest of `recent` (most recent last) whose own pronoun is it, or unknown (never
 * when `strict`: "their" is a group's unless the person is "they"); null when no one fits ("Her knuckles"
 * after Bram Holloway's action is no action of his).
 */
export function antecedent(
  pronoun: string,
  recent: readonly string[],
  people: readonly ActionPerson[],
  strict = false,
  /** The people the rest of its sentence names: never its antecedent ("Her eyes flick to Inspector Mira Kettle" is never
   * Mira's; the operator's Missing Merchant, 2026-12-08). ActionLines.py's twin. */
  besides: readonly string[] = [],
): string | null {
  for (const id of [...recent].reverse()) {
    if (besides.includes(id)) continue;
    const theirs = pronounOf(people.find((one) => one.id === id));
    if (theirs === pronoun || (theirs === null && !strict)) return id;
  }
  return null;
}

/**
 * Whose action a sentence is, its words after the subject, and whether the subject is a possessive: a present
 * person's name (whole, first name or alias) opening it, or a pronoun meaning one of `recent` (antecedent). A
 * possessive's words keep it ("'s spine stiffens"). [null, sentence, false] when neither.
 */
function who(
  sentence: string,
  people: readonly ActionPerson[],
  recent: readonly string[],
  lead = true,
): [string | null, string, boolean] {
  const stripped = sentence.trimStart();
  // A short lead-in before the subject ("Behind her, Corin Ashvale peeks out", the operator, 2026-12-04: "Zero
  // narration"): the person after it acts. ActionLines.py's twin.
  // Its own opening subject first ("he mutters, his voice rough": his, not a lead-in's); a lead-in only when no one
  // opens it.
  const found = lead ? who(stripped, people, recent, false) : null;
  if (found !== null && found[0] !== null) return found;
  const opened = lead ? /^([^,.;:!?"“]{1,40}),\s+([\s\S]+)/u.exec(stripped) : null;
  if (opened !== null && (opened[1] ?? '').trim().split(/\s+/u).length <= LEAD_WORDS) {
    const after = who(opened[2] ?? '', people, recent, false);
    if (after[0] !== null) return after;
  }
  if (found !== null) return [null, sentence, false];
  for (const person of [...people].sort((a, b) => b.name.length - a.name.length)) {
    const names = [person.name, ...(person.aliases ?? []), ...shortNames(person.name)]
      .map((one) => one.trim())
      .filter((one) => one !== '');
    for (const name of [...new Set(names)].sort((a, b) => b.length - a.length)) {
      const match = new RegExp(`^${escape(name)}(['’]s\\b)?\\s+([\\s\\S]*)`, 'u').exec(stripped);
      if (match !== null) {
        const owned = match[1] !== undefined;
        // Her name, her report, her seal: a thing of hers, told by the narrator.
        if (owned && !bodily(match[2] ?? '')) return [null, sentence, false];
        return [person.id, owned ? `'s ${match[2] ?? ''}` : (match[2] ?? ''), owned];
      }
    }
  }
  // A subject pronoun in a contraction ("She's been here since sundown", scen199's Ysolde, saved as "Ysolde Varrin
  // She's been here..."): theirs, the contraction kept as the stored form's ("'s been here..."). ActionLines.py's twin.
  const short = /^(\w+)['’](s|d|ll)\s+([\s\S]*)/u.exec(stripped);
  if (short !== null && PRONOUNS.includes((short[1] ?? '').toLowerCase())) {
    const found = antecedent((short[1] ?? '').toLowerCase(), recent, people, false, namedIn(short[3] ?? '', people));
    if (found !== null) return [found, `'${short[2] ?? ''} ${short[3] ?? ''}`, true];
  }
  const first = /^(\w+)\s+([\s\S]*)/.exec(stripped);
  const word = (first?.[1] ?? '').toLowerCase();
  const besides = first === null ? [] : namedIn(first[2] ?? '', people);
  if (first !== null && PRONOUNS.includes(word)) {
    const found = antecedent(word, recent, people, false, besides);
    if (found !== null) return [found, first[2] ?? '', false];
  }
  const owner = Object.hasOwn(POSSESSIVE_OPENERS, word) ? POSSESSIVE_OPENERS[word] : undefined;
  if (first !== null && owner !== undefined && bodily(first[2] ?? '')) {
    const found = antecedent(owner, recent, people, word === 'their', besides);
    if (found !== null) return [found, `'s ${first[2] ?? ''}`, true];
  }
  return [null, sentence, false];
}

/** The people a sentence's words name (whole name, first name or alias), as whole words. ActionLines.py's twin. */
function namedIn(words: string, people: readonly ActionPerson[]): string[] {
  return people
    .filter((person) =>
      [person.name, ...(person.aliases ?? []), ...shortNames(person.name)]
        .map((one) => one.trim())
        .some((one) => one !== '' && new RegExp(`\\b${escape(one)}\\b`, 'u').test(words)),
    )
    .map((person) => person.id);
}

/** The most words a lead-in before a sentence's subject has ("Behind her,", "At the bar,"). */
const LEAD_WORDS = 6;

/** Whether a sentence opens on the world, not a person (contract action_lines.world_openers). */
function opensOnWorld(sentence: string): boolean {
  const first = /^\W*(\w+)/.exec(sentence);
  return first !== null && WORLD_OPENERS.includes((first[1] ?? '').toLowerCase());
}

/**
 * Whether a sentence opens on a possessive ("Old Hesk's weathered face tightens", "His gaze lingers..."): asked
 * only when no one present it could mean was found (who), when it is narration.
 */
function possessed(sentence: string, people: readonly ActionPerson[]): boolean {
  const stripped = sentence.trimStart();
  const first = /^\W*(\w+)/.exec(stripped);
  if (first !== null && Object.hasOwn(POSSESSIVE_OPENERS, (first[1] ?? '').toLowerCase())) return true;
  return people.some((person) =>
    [person.name, ...shortNames(person.name), ...(person.aliases ?? [])].some(
      (name) => name.trim() !== '' && stripped.startsWith(`${name.trim()}'s`),
    ),
  );
}

/**
 * A character's own sentence with no person as its subject, as their lines: a quote-led one is their speech,
 * and a tag after it with them as subject ("...," he mutters) their action; null when it opens on the world
 * or a possessive of no one present (narration). Their plain words are their speech, as their plain reply is: never
 * "Narrator:" in their own message (live run, build58).
 */
function ownWords(line: ActionLine, sentence: string, speaker: string, people: readonly ActionPerson[]): Placed[] | null {
  if (opensOnWorld(sentence) || possessed(sentence, people)) return null;
  const said: Placed = { ...line, speaker_id: speaker, kind: 'say', manner: line.manner ?? null, text: '' };
  if (!sentence.trimStart().startsWith('"') && !sentence.trimStart().startsWith('“')) {
    return [{ ...said, text: sentence.trim() }];
  }
  const quoted = [...sentence.matchAll(QUOTED)]
    .map((part) => (part[1] ?? '').trim())
    .filter((part) => part !== '')
    .join(' ')
    .replace(/[,;: ]+$/, '');
  const tail = sentence.replace(QUOTED, '').replace(/^[ ,;:]+|[ ,;:]+$/g, '');
  const lines: Placed[] = quoted === '' ? [] : [{ ...said, text: quoted }];
  if (tail === '') return lines;
  const [actor, rest, owned] = who(tail, people, [speaker]);
  if (actor !== speaker || !/^[\w']/.test(rest)) return null;
  return [
    ...lines,
    {
      speaker_id: speaker,
      kind: 'do',
      manner: null,
      target_id: null,
      target_name: null,
      text: owned ? rest : action(rest),
    },
  ];
}

/** An action's words with its first verb in the present: "rose from her seat." rises from her seat. */
/**
 * A quote-led sentence of a person's (`"The ink," she murmurs, more to herself...`) as their lines: the quoted words
 * their speech, and a tag after it with them as subject their action; a tag about anyone else is narration.
 */
function said(line: ActionLine, sentence: string, speaker: string, people: readonly ActionPerson[]): Placed[] {
  const quoted = [...sentence.matchAll(QUOTED)]
    .map((part) => (part[1] ?? '').trim())
    .filter((part) => part !== '')
    .join(' ')
    .replace(/[,;: ]+$/, '');
  const tail = sentence.replace(QUOTED, '').replace(/^[ ,;:]+|[ ,;:]+$/g, '');
  const lines: Placed[] =
    quoted === '' ? [] : [{ ...line, speaker_id: speaker, kind: 'say', manner: line.manner ?? null, text: quoted }];
  if (tail === '') return lines;
  const blank = { manner: null, target_id: null, target_name: null };
  const [actor, rest, owned] = who(tail, people, [speaker]);
  if (actor === speaker && /^[\w']/.test(rest))
    return [...lines, { ...blank, speaker_id: speaker, kind: 'do', text: owned ? rest : action(rest) }];
  return [...lines, { ...blank, speaker_id: null, kind: 'narrate', text: tail }];
}

/**
 * Whose a quote in the narration is: the person its tag makes the subject ("she murmurs"), else, with no tag, the
 * person whose line it follows (Delphine Halloway's "There was... an incident..." after her own action, chat
 * d219ba90); null when the tag is about no one present, or nothing of a person's comes before it.
 */
function quoteSpeaker(
  sentence: string,
  people: readonly ActionPerson[],
  recent: readonly string[],
  lines: readonly Placed[],
): string | null {
  const tail = sentence.replace(QUOTED, '').replace(/^[ ,;:]+|[ ,;:]+$/g, '');
  if (tail !== '') return who(tail, people, recent)[0];
  const before = lines.at(-1);
  return before !== undefined && before.speaker_id !== null && (before.kind === 'do' || before.kind === 'say')
    ? before.speaker_id
    : null;
}

/** An action's words in the simple present: its first verb and every perfect, progressive or negated past (inPresent). */
function action(rest: string): string {
  const first = /^(\w+)([\s\S]*)/.exec(rest);
  return inPresent(first === null ? rest : `${present(first[1] ?? '')}${first[2] ?? ''}`);
}

/** A participle or past as the present, third person ("drifted" drifts, "gone" goes). */
function third(verb: string): string {
  const word = verb.toLowerCase();
  return Object.hasOwn(PARTICIPLES, word) ? (PARTICIPLES[word] ?? word) : present(verb);
}

/** A third-person present as its base form ("moves" move, "watches" watch, "goes" go, "carries" carry). */
function base(thirdPerson: string): string {
  const word = thirdPerson.toLowerCase();
  if (word === 'is') return 'be';
  if (word.endsWith('ies') && word.length > 4) return `${word.slice(0, -3)}y`;
  if (['sses', 'shes', 'ches', 'xes', 'zes', 'oes'].some((end) => word.endsWith(end))) return word.slice(0, -2);
  return word.endsWith('s') ? word.slice(0, -1) : word;
}

/**
 * An action's perfect, progressive and negated pasts in the simple present (the operator, 2026-12-04: "it should be
 * present always"): "hasn't moved" doesn't move, "has drifted" drifts, "had been watching" is watching, "was watching"
 * is watching, "didn't move" doesn't move, "wasn't" isn't. ActionLines.py's in_present.
 */
export function inPresent(text: string): string {
  return text
    .replace(/\b(?:hasn't|hadn't|haven't)\s+been\b/giu, "isn't")
    .replace(/\b(?:hasn't|hadn't|haven't|didn't)\s+(\w+)/giu, (_all, verb: string) => `doesn't ${base(third(verb))}`)
    .replace(/\b(?:had|has|have)\s+been\s+(\w+ing)\b/giu, 'is $1')
    .replace(/\b(?:had|has|have)\s+(\w+)/giu, (all, verb: string) =>
      Object.hasOwn(PARTICIPLES, verb.toLowerCase()) || verb.toLowerCase().endsWith('ed') ? third(verb) : all,
    )
    .replace(/\bwasn't\b/giu, "isn't")
    .replace(/\bwas\s+(\w+ing)\b/giu, 'is $1');
}

/** The last present person a text names, or null. */
function named(text: string, people: readonly ActionPerson[]): string | null {
  let at = -1;
  let found: string | null = null;
  for (const person of people) {
    for (const name of [person.name, ...shortNames(person.name), ...(person.aliases ?? [])]) {
      for (const match of text.matchAll(new RegExp(`\\b${escape(name)}\\b`, 'g'))) {
        if (match.index > at) {
          at = match.index;
          found = person.id;
        }
      }
    }
  }
  return found;
}

/**
 * The runs with every present person's action an action line of theirs, in present tense, and the sentences
 * that weren't (for the formatter's second try). Speech is left as it is.
 */
export function actionLines(
  runs: readonly ActionRun[],
  people: readonly ActionPerson[],
): { runs: ActionRun[]; wrong: string[] } {
  const names = new Map(people.map((one) => [one.id, one.name]));
  let lines: Placed[] = [];
  const wrong: string[] = [];
  // Who a pronoun may mean, the most recent last.
  const recent: string[] = [];
  // Which lines are a screen block's, and whether one is open.
  let screen = new Set<number>();
  let onScreen = false;
  const done: ActionRun[] = [];
  for (const run of reheaded(quotesWhole(runs), people)) {
    if (run.speaker_id === null && run.speaker_name !== null && run.speaker_name !== '') {
      // Someone the formatter named who isn't in the cast yet: their run as it is. Read as narration it lost its
      // subject (build96's Tavern Start: "The thin man scrambles backward" saved as the narrator's "scrambles
      // backward"). ActionLines.py's twin.
      done.push(...grouped(lines, names, screen));
      lines = [];
      screen = new Set<number>();
      done.push({ ...run, lines: run.lines.map((line) => ({ ...line })) });
      continue;
    }
    // In a character's own run, "he" or "she" first means that character.
    if (run.speaker_id !== null) recent.push(run.speaker_id);
    const speaker = run.speaker_id;
    for (const line of run.lines) {
      const text = line.text;
      if (line.kind === 'narrate' || speaker === null) {
        const [pieces, open] = screenApart(text, onScreen);
        onScreen = open;
        for (const [shown, piece] of pieces) {
          if (shown) {
            // A screen's line is the narrator's, as written.
            screen.add(lines.length);
            lines.push({ ...line, speaker_id: null, kind: 'narrate', text: piece });
            continue;
          }
          for (const sentence of sentences(piece)) {
            if (speaker === null && /^\s*["“]/u.test(sentence)) {
              // A quote in the narration is the speech of whom its tag names, or of whoever just acted.
              const voice = quoteSpeaker(sentence, people, recent, lines);
              if (voice !== null) {
                wrong.push(sentence.trim());
                lines.push(...said(line, sentence, voice, people));
                recent.push(voice);
                continue;
              }
            }
            const [actor, rest, owned] = who(sentence, people, recent);
            if (actor === null || !(owned || /^\w/.test(rest)) || rest.startsWith('"') || rest.startsWith('“')) {
              // In a character's own run, a sentence without a person as subject is their words unless it opens
              // on the world ("The ferry bumps...", live run 2026-11-24) or a possessive: then it's narration.
              // The seat's perception ("You lean closer.") is the narrator's, in anyone's run.
              const own = speaker === null || secondPerson(sentence) ? null : ownWords(line, sentence, speaker, people);
              if (own !== null) {
                lines.push(...own);
                continue;
              }
              if (speaker !== null) wrong.push(sentence.trim());
              lines.push({ ...line, speaker_id: null, kind: 'narrate', text: sentence });
              const mentioned = named(sentence, people);
              if (mentioned !== null) recent.push(mentioned);
              continue;
            }
            wrong.push(sentence.trim());
            lines.push({
              speaker_id: actor,
              kind: 'do',
              manner: null,
              target_id: null,
              target_name: null,
              text: owned ? rest : action(rest),
            });
            recent.push(actor);
          }
        }
        continue;
      }
      if (line.kind === 'do') {
        // A sentence of it that opens on the world ("The ferry bumps against the post", live run 2026-11-24, in
        // Old Hesk's own turn) is narration, never the actor's action; the rest stay one action line.
        const parts = sentences(text);
        let own: string[] = [];
        for (const whole of parts.length > 0 ? parts : [text]) {
          // An action carrying a quote is the action and the person's speech (chat d219ba90: "Tamsin Reed
          // \"Different batches can fade...\" She straightens up" saved as one action line).
          const marks = ['"', '“'].map((mark) => whole.indexOf(mark)).filter((at) => at >= 0);
          if (marks.length > 0) {
            const at = Math.min(...marks);
            const before = whole
              .slice(0, at)
              .trim()
              .replace(/[,:;]+$/, '')
              .trim();
            if (before !== '') own.push(before);
            if (own.length > 0) {
              lines.push(ownLine(line, speaker, own.join(' '), people, names, wrong));
              own = [];
            }
            wrong.push(`${names.get(speaker) ?? ''} ${whole}`.trim());
            lines.push(...said(line, whole.slice(at), speaker, people));
            continue;
          }
          const sentence = whole;
          // The seat's perception ("You lean closer.") and a thing of someone's in the stored form ("'s name is
          // written ...") are narration, never this person's action.
          const thing = /^['’]s\s+([\s\S]*)/u.exec(sentence);
          if (secondPerson(sentence) || (thing !== null && !bodily(thing[1] ?? ''))) {
            if (own.length > 0) {
              lines.push(ownLine(line, speaker, own.join(' '), people, names, wrong));
              own = [];
            }
            wrong.push(`${names.get(speaker) ?? ''} ${sentence}`.trim());
            lines.push({
              ...line,
              speaker_id: null,
              kind: 'narrate',
              text: thing === null ? sentence : `${names.get(speaker) ?? ''}${sentence}`,
            });
            continue;
          }
          const [actor, rest, owned] = who(sentence, people, [...recent, speaker]);
          if (owned && actor !== null) {
            // "Old Hesk's weathered face tightens" in his own turn: his action, as Old Hesk's ...
            if (own.length > 0) {
              lines.push(ownLine(line, speaker, own.join(' '), people, names, wrong));
              own = [];
            }
            wrong.push(`${names.get(speaker) ?? ''} ${sentence}`.trim());
            lines.push({ ...line, speaker_id: actor, kind: 'do', text: rest });
            continue;
          }
          if ((opensOnWorld(sentence) && actor === null) || possessed(sentence, people)) {
            if (own.length > 0) {
              lines.push(ownLine(line, speaker, own.join(' '), people, names, wrong));
              own = [];
            }
            wrong.push(`${names.get(speaker) ?? ''} ${sentence}`.trim());
            lines.push({ ...line, speaker_id: null, kind: 'narrate', text: sentence });
          } else {
            own.push(sentence);
          }
        }
        if (own.length > 0) lines.push(ownLine(line, speaker, own.join(' '), people, names, wrong));
      } else {
        lines.push({ ...line, speaker_id: speaker });
      }
      recent.push(speaker);
    }
  }
  return { runs: [...done, ...grouped(lines, names, screen)], wrong };
}

/** An action line of the speaker's, its own subject taken off and its first verb in the present. */
function ownLine(
  line: ActionLine,
  speaker: string,
  text: string,
  people: readonly ActionPerson[],
  names: ReadonlyMap<string, string>,
  wrong: string[],
): Placed {
  const [actor, rest, owned] = who(text, people, [speaker]);
  // Their own name before an aside ("Kettle, who's been silent until now, taps her pipe", chat d219ba90) is the
  // name the stored form already gives: stored "Inspector Mira Kettle, who's been silent...", never "Kettle Kettle".
  const name = names.get(speaker) ?? '';
  for (const form of [...new Set([name, ...shortNames(name)])]
    .filter((one) => one !== '')
    .sort((a, b) => b.length - a.length)) {
    if (new RegExp(`^${escape(form)},\\s`, 'u').test(text)) {
      wrong.push(`${name} ${text}`.trim());
      return { ...line, speaker_id: speaker, text: text.slice(form.length) };
    }
  }
  const fixed = owned && actor === speaker ? rest : action(actor === speaker ? rest : text);
  if (fixed !== text) wrong.push(`${names.get(speaker) ?? ''} ${text}`.trim());
  return { ...line, speaker_id: speaker, text: fixed };
}

/** Lines into runs again: one per stretch of the same speaker (the narrator's sentences one paragraph). */
function grouped(lines: readonly Placed[], names: ReadonlyMap<string, string>, screen: ReadonlySet<number>): ActionRun[] {
  const runs: ActionRun[] = [];
  for (const [at, { speaker_id: speaker, ...line }] of lines.entries()) {
    const previousRun = runs.at(-1);
    // A screen block's lines are each their own.
    const joins = !screen.has(at) && !screen.has(at - 1);
    if (
      joins &&
      speaker === null &&
      previousRun !== undefined &&
      previousRun.speaker_id === null &&
      previousRun.lines.length > 0
    ) {
      const previous = previousRun.lines[previousRun.lines.length - 1];
      if (previous !== undefined) {
        previousRun.lines[previousRun.lines.length - 1] = { ...previous, text: `${previous.text} ${line.text}`.trim() };
      }
      continue;
    }
    if (previousRun !== undefined && previousRun.speaker_id === speaker) {
      previousRun.lines.push({ ...line });
      continue;
    }
    runs.push({
      speaker_id: speaker,
      speaker_name: speaker === null ? null : (names.get(speaker) ?? null),
      lines: [{ ...line }],
    });
  }
  return runs;
}

export interface SavedPart {
  speaker_id: string | null;
  speaker_name?: string | null;
  text: string;
}

/**
 * The parts a narration is saved as (the reader's split, lib's narrateSegments), with every present person's
 * action in the narrator's parts made their action line, as the server's credited_runs saves them: a
 * speaker's own part is kept as written; an action found in the narration is that person's line ("Old Hesk
 * shifts his weight", live run 2026-11-24). With multi-actor turns off (`solo`) the narrator voices no one,
 * so an action found is cut, never saved as narration (d3c8288).
 */
export function actedParts(parts: readonly SavedPart[], people: readonly ActionPerson[], solo = false): SavedPart[] {
  const known = new Set(people.map((person) => person.id));
  const narrator = (part: SavedPart): boolean => part.speaker_id === null && (part.speaker_name ?? '') === '';
  const out: SavedPart[] = [];
  let context: ActionRun | null = null;
  for (const part of parts) {
    if (!narrator(part)) {
      out.push(part);
      // The speaker a following "she" means: a person of the scene's.
      if (part.speaker_id !== null && known.has(part.speaker_id)) {
        const line: ActionLine = { kind: 'say', manner: null, target_id: null, target_name: null, text: part.text };
        context = { speaker_id: part.speaker_id, speaker_name: null, lines: [line] };
      }
      continue;
    }
    const told: ActionRun = {
      speaker_id: null,
      speaker_name: null,
      lines: [{ kind: 'narrate', manner: null, target_id: null, target_name: null, text: part.text }],
    };
    const { runs: acted } = actionLines(context === null ? [told] : [context, told], people);
    // The context's own line goes; an action of the same speaker's grouped after it stays.
    const runs =
      context === null
        ? acted
        : acted
            .map((run, index) => (index === 0 ? { ...run, lines: run.lines.slice(1) } : run))
            .filter((run) => run.lines.length > 0);
    for (const run of runs) {
      if (run.speaker_id === null) {
        const text = run.lines.map((line) => line.text).join(' ');
        if (text.trim() !== '') out.push({ speaker_id: null, text });
        continue;
      }
      if (solo) continue;
      out.push({
        speaker_id: run.speaker_id,
        text: formatPlayerLines(
          run.lines.map((line) => ({
            speaker_id: run.speaker_id ?? '',
            kind: line.kind,
            manner: null,
            target_id: line.target_id,
            target_name: line.target_name,
            text: line.text,
          })),
          people,
        ),
      });
      const line = run.lines.at(-1);
      if (line !== undefined) context = { speaker_id: run.speaker_id, speaker_name: null, lines: [line] };
    }
  }
  return out;
}
