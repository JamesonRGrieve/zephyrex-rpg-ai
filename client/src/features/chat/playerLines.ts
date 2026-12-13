// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Structured lines (the operator, 2026-11-21): the person's message and the AI's answers, one item per
 * line, so every line says who speaks or acts. say: `Name (to Target): "text"` with an optional
 * manner (`to X, whispers`, `to everyone, shouts`, `vox to X`, `voxcast`); do: `Name action…`, or
 * `Name's …` for an action of theirs told by its possessive (`Delphine Halloway's spine stiffens`: its text
 * `'s spine stiffens`); narrate: `Narrator: text`; any other line is narration. Pure, and held to
 * contract/player-lines-cases.json with ai_chat/PlayerLines.py.
 */
import { OPENING, PLAYER_LINES, PROMPT, TABLE } from '~/contract';

export type Manner = (typeof PLAYER_LINES.manners)[number];

export interface PlayerLine {
  speaker_id: string | null;
  kind: 'say' | 'do' | 'narrate';
  /** How a line is said; null for do and narrate. */
  manner: Manner | null;
  /** Whom it's said to or done at (a person), null for everyone or none. */
  target_id: string | null;
  /** The target as written, when it names no person ("the Neverborn"); null otherwise. */
  target_name: string | null;
  text: string;
}

type Person = { id: string; name: string; aliases?: readonly string[] | null };

/** Each person's name forms, longest first: the full name, each alias whole (how the party sees them unnamed:
 * Naming.described_people), and a first name unique among them. */
function forms(people: readonly Person[]): { form: string; id: string }[] {
  const firsts = new Map<string, number>();
  for (const person of people) {
    const first = person.name.trim().split(/\s+/)[0]?.toLowerCase() ?? '';
    firsts.set(first, (firsts.get(first) ?? 0) + 1);
  }
  const found: { form: string; id: string }[] = [];
  for (const person of people) {
    const full = person.name.trim();
    if (full === '') continue;
    found.push({ form: full, id: person.id });
    // scen189, 2026-12-12: "The thin dice man (to everyone): ..." in Mags's reply, Tobin Reddle's line, saved as the
    // narrator's.
    for (const alias of person.aliases ?? []) {
      if (alias.trim() !== '') found.push({ form: alias.trim(), id: person.id });
    }
    const first = full.split(/\s+/)[0] ?? '';
    if (
      first !== full &&
      first.length >= 3 &&
      !PLAYER_LINES.articles.includes(first.toLowerCase()) &&
      firsts.get(first.toLowerCase()) === 1
    )
      found.push({ form: first, id: person.id });
  }
  return found.sort((a, b) => b.form.length - a.form.length);
}

const named = (said: string, people: readonly Person[]): string | null =>
  forms(people).find((one) => one.form.toLowerCase() === said.trim().toLowerCase())?.id ?? null;

/** Who opens a line, and what follows the name; null when no one does. */
function opening(line: string, people: readonly Person[]): { id: string; rest: string } | null {
  for (const one of forms(people)) {
    if (line.slice(0, one.form.length).toLowerCase() !== one.form.toLowerCase()) continue;
    const rest = line.slice(one.form.length);
    if (rest === '' || /^(?:[\s(:]|['’]s\s)/u.test(rest)) return { id: one.id, rest };
  }
  return null;
}

/**
 * A say line's words without their quotes: only a single quoted span is unquoted. Speech with an action
 * after it ("…tonight." She plants her hammer. "Sit.") keeps its quotes (build37: the first lost its
 * opening quote, the last its closing one).
 */
/**
 * A say line's words with any quotes of their own taken off once, so the stored line has exactly one pair (the
 * operator, 2026-11-25, chat d219ba90 05:33, "Even more quote mangling": Tamsin Reed (to everyone): ""The watch
 * report says..."""). Speech with a quote inside it (an action between two quotes) keeps them; a single-quoted
 * citation inside it ('business partner reports no recent disputes.') stays as it is.
 */
export function bareSpeech(text: string): string {
  const trimmed = text.trim();
  const inner = trimmed.replace(/^["“”]+|["“”]+$/gu, '').trim();
  return /["“”]/u.test(inner) ? trimmed : inner;
}

const unquote = (text: string): string => {
  const trimmed = text.trim();
  return /^["“][^"“”]*["”]$/u.test(trimmed) ? trimmed.slice(1, -1) : trimmed;
};

/** How a say's parenthesis reads: its manner and its target (null: everyone). */
function said(
  paren: string,
  people: readonly Person[],
): { manner: Manner; target_id: string | null; target_name: string | null } {
  const text = paren.trim();
  if (text.toLowerCase() === 'voxcast') return { manner: 'voxcast', target_id: null, target_name: null };
  const vox = /^vox\s+to\s+(.+)$/iu.exec(text);
  if (vox !== null)
    return { manner: 'vox', target_id: target(vox[1] ?? '', people), target_name: unnamed(vox[1] ?? '', people) };
  const to = /^to\s+(.+?)(?:\s*,\s*(\w+))?$/iu.exec(text);
  if (to === null) return { manner: 'speak', target_id: null, target_name: null };
  const word = (to[2] ?? '').toLowerCase();
  const manner = (Object.entries(PLAYER_LINES.manner_words).find(([, verb]) => verb === word)?.[0] ?? 'speak') as Manner;
  return { manner, target_id: target(to[1] ?? '', people), target_name: unnamed(to[1] ?? '', people) };
}

const target = (name: string, people: readonly Person[]): string | null =>
  name.trim().toLowerCase() === PLAYER_LINES.everyone ? null : named(name, people);

/** A target as written when it names no person (and isn't everyone); null otherwise. */
const unnamed = (name: string, people: readonly Person[]): string | null =>
  name.trim() === '' || name.trim().toLowerCase() === PLAYER_LINES.everyone || named(name, people) !== null
    ? null
    : name.trim();

/** Who a line is spoken by, for a live stream's switch; null for the narrator or no one. */
export function lineSpeaker(line: string, people: readonly Person[]): string | null {
  const trimmed = line.trim();
  if (trimmed.toLowerCase().startsWith(`${PLAYER_LINES.narrator.toLowerCase()}:`)) return null;
  return opening(trimmed, people)?.id ?? null;
}

const NONE = { manner: null, target_id: null, target_name: null } as const;

/** A message's items, one per non-blank line. */
export function parsePlayerLines(text: string, people: readonly Person[]): PlayerLine[] {
  const items: PlayerLine[] = [];
  for (const raw of text.split('\n')) {
    const line = raw.trim();
    if (line === '') continue;
    const narrator = new RegExp(`^${PLAYER_LINES.narrator}:\\s*(.*)$`, 'isu').exec(line);
    if (narrator !== null) {
      items.push({ ...NONE, speaker_id: null, kind: 'narrate', text: (narrator[1] ?? '').trim() });
      continue;
    }
    const open = opening(line, people);
    if (open === null) {
      items.push({ ...NONE, speaker_id: null, kind: 'narrate', text: line });
      continue;
    }
    const say = /^\s*\(([^)]*)\)\s*:\s*(.*)$/su.exec(open.rest);
    if (say !== null) {
      items.push({ speaker_id: open.id, kind: 'say', ...said(say[1] ?? '', people), text: unquote(say[2] ?? '') });
      continue;
    }
    const colon = /^\s*:\s*(.*)$/su.exec(open.rest);
    if (colon !== null) {
      items.push({ ...NONE, speaker_id: open.id, kind: 'say', manner: 'speak', text: unquote(colon[1] ?? '') });
      continue;
    }
    // A do with its target (the operator: a punch at the hostile was read as at a team mate).
    const at = /^\s*\(at\s+([^)]+)\)\s*(.*)$/isu.exec(open.rest);
    if (at !== null) {
      const whom = at[1] ?? '';
      items.push({
        ...NONE,
        speaker_id: open.id,
        kind: 'do',
        target_id: target(whom, people),
        target_name: unnamed(whom, people),
        text: (at[2] ?? '').trim(),
      });
      continue;
    }
    const owned = /^['’]s\s+([\s\S]*)$/u.exec(open.rest);
    if (owned !== null) {
      items.push({ ...NONE, speaker_id: open.id, kind: 'do', text: `'s ${(owned[1] ?? '').trim()}` });
      continue;
    }
    items.push({ ...NONE, speaker_id: open.id, kind: 'do', text: open.rest.trim() });
  }
  return items;
}

/** Items as lines again: what parsePlayerLines reads back. */
/**
 * Speech with an action inside it ("…And because…" He glances back at the portrait. ", things that die…") split
 * into its speech, the action and the rest of its speech (the operator, 2026-11-25: "Garrows line is mangled"). An
 * action told by its speaker's pronoun is theirs; any other is the narrator's. Twin of PlayerLines.with_beats.
 */
export function withBeats(items: readonly PlayerLine[]): PlayerLine[] {
  const quote = /["“”]/u;
  return items.flatMap((item): PlayerLine[] => {
    const text = item.text.trim();
    if (item.kind !== 'say' || !quote.test(text.replace(/^["“”]+|["“”]+$/gu, ''))) return [item];
    let inner = quote.test(text.charAt(0)) ? text.slice(1) : text;
    inner = inner !== '' && quote.test(inner.charAt(inner.length - 1)) ? inner.slice(0, -1) : inner;
    const parts = inner.split(/["“”]/u);
    if (parts.length % 2 === 0) return [item];
    return parts.flatMap((part, index): PlayerLine[] => {
      const piece = part.trim();
      if (index % 2 === 0) {
        const said = piece.replace(/^[,;:\-— ]+/u, '').trim();
        return said === '' ? [] : [{ ...item, text: said.charAt(0).toUpperCase() + said.slice(1) }];
      }
      if (piece === '') return [];
      const beat = { ...item, target_id: null, target_name: null, manner: null };
      if (/^(?:he|she|they|it)\s+/iu.test(piece))
        return [{ ...beat, kind: 'do', text: piece.replace(/^(?:he|she|they|it)\s+/iu, '') }];
      if (/^(?:his|her|their|its)\s+/iu.test(piece))
        return [{ ...beat, kind: 'do', text: `'s ${piece.replace(/^(?:his|her|their|its)\s+/iu, '')}` }];
      return [{ ...beat, kind: 'narrate', text: piece }];
    });
  });
}

/**
 * An action with its speaker's own name (whole, first or last) off its front, as the stored form puts the name there
 * itself (build96's Tavern Start: "Brakka Ironmantle Ironmantle, the broad dwarf..."). PlayerLines.py's twin.
 */
function withoutOwnName(text: string, who: string): string {
  const forms = [...new Set([who, ...who.split(/\s+/u).filter((part) => part.length > 2)])].sort(
    (a, b) => b.length - a.length,
  );
  for (const form of forms) {
    const found = new RegExp(`^\\s*${form.replace(/[.*+?^${}()|[\]\\]/gu, '\\$&')}(?=['’,\\s])`, 'u').exec(text);
    if (found !== null) {
      const rest = text.slice(found[0].length);
      return /^(?:['’]s|,)\s/u.test(rest) ? rest : rest.trimStart();
    }
  }
  // Nor a pronoun standing for it (the operator's Missing Merchant, 2026-12-11: "The Barkeep She keeps her grip on ..."
  // from a "do" of "She keeps her grip on ..."): a subject pronoun goes, a possessive joins the name.
  const subject = /^\s*(?:He|She|They|It)\s+(?=[a-z])/u.exec(text);
  if (subject !== null) return text.slice(subject[0].length);
  const possessive = /^\s*(?:His|Her|Their|Its)\s+(?=[a-z])/u.exec(text);
  return possessive === null ? text : `'s ${text.slice(possessive[0].length)}`;
}

export function formatPlayerLines(items: readonly PlayerLine[], people: readonly Person[]): string {
  const name = (id: string | null): string => people.find((person) => person.id === id)?.name.trim() ?? '';
  return withBeats(items)
    .map((given) => {
      const who = name(given.speaker_id);
      const item = given.kind === 'do' && who !== '' ? { ...given, text: withoutOwnName(given.text, who) } : given;
      if (item.kind === 'narrate' || who === '') return `${PLAYER_LINES.narrator}: ${item.text}`;
      const whom = (item.target_id === null ? '' : name(item.target_id)) || (item.target_name ?? '');
      // A possessive, or an aside on the name ("Inspector Mira Kettle, who's been silent..."), joins it.
      if (item.kind === 'do' && /^(?:['’]s|,)\s/u.test(item.text)) return `${who}${item.text}`;
      if (item.kind === 'do') return whom === '' ? `${who} ${item.text}` : `${who} (at ${whom}) ${item.text}`;
      const to = whom || PLAYER_LINES.everyone;
      const manner = item.manner ?? 'speak';
      const paren =
        manner === 'voxcast'
          ? 'voxcast'
          : manner === 'vox'
            ? `vox to ${to}`
            : manner === 'whisper' || manner === 'shout'
              ? `to ${to}, ${PLAYER_LINES.manner_words[manner]}`
              : `to ${to}`;
      return `${who} (${paren}): "${bareSpeech(item.text)}"`;
    })
    .join('\n');
}

/**
 * A model's note to itself or the table, not a line of the story: after an optional speaker header ("Ysolde's
 * Rivermen (to everyone): "), a quote or markup, "Mechanical note:", "OOC:", "GM note:" and the like. The twin of
 * PlayerLines._META_NOTE.
 */
const META_NOTE = new RegExp(
  '^\\s*(?:[^:"\\u201c\\n]{1,80}:\\s*)?["\\u201c]?[\\s_*(\\[]*' +
    "(?:(?:mechanical|meta|gm|game[- ]master|system|rules?|author['\\u2019]?s?|narrator['\\u2019]?s?" +
    '|ooc|out[- ]of[- ]character)\\s+note|ooc|out[- ]of[- ]character)\\s*:',
  'iu',
);

/** The narrator's own label off each line it opens ("Narrator: Mags vaults the bar"): PlayerLines.without_narrator_label. */
export function withoutNarratorLabel(text: string): string {
  return text.replace(/^[ \t]*(?:the\s+)?(?:narrator|gm|game\s+master)[ \t]*:[ \t]*/gimu, '');
}

/**
 * An unlabelled line in an assistant's or an agent's own voice (run100's pell, chat 8a8a8ef6: "I'll continue with the
 * next turn. Let me know what you'd like to do!" saved as the narrator's line between two combat turns). A labelled
 * line is speech ("Brakka: I'll roll the barrel"), never this; the narrator's own label is no one's. PlayerLines._aside.
 */
function aside(line: string): boolean {
  const said = withoutNarratorLabel(line)
    .replace(/^[\s_*[(]+/u, '')
    .toLowerCase();
  if (said === '' || /^[^:"“\n]{1,80}:/u.test(said)) return false;
  const openings = [...TABLE.voice.assistant_openings, ...TABLE.voice.agent_openings, ...PLAYER_LINES.aside_openings];
  return openings.some((word) => said.startsWith(word));
}

/**
 * A reply with a model's out-of-character note taken out (run100's brannoc: "_Mechanical note: Brannoc is not a PC
 * …" said aloud), and any line in an assistant's own voice. OOC never enters the story (docs/DESIGN.md,
 * Out-of-character). The twin of PlayerLines.without_meta_notes.
 */
export function withoutMetaNotes(text: string): string {
  return text
    .split('\n')
    .filter((line) => !(META_NOTE.test(line) || aside(line)))
    .join('\n')
    .replace(/^\n+|\n+$/gu, '');
}

/** The lines withoutMetaNotes would take out: a model's out-of-character note or an assistant's aside (stepped_out). */
export function metaLines(text: string): string[] {
  return text
    .split('\n')
    .filter((line) => line.trim() !== '' && (META_NOTE.test(line) || aside(line)))
    .map((line) => line.trim());
}

/** The lines that copy the opening's "With you: ..." line (twin of PlayerLines.company_lines; flagged retold). */
export function companyLines(text: string): string[] {
  const head = (OPENING.with.split('{{')[0] ?? '').trim();
  return text
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => head !== '' && line.startsWith(head));
}

/**
 * A voice's reply up to the first line in the narrator's name: a voice writes its own words, never the narrator's (the
 * server's _save_plain cut, made before story_reply, which takes "Narrator:" off every line; build87's suite, chat
 * 23783e70, and its build96 regression: '"Hold the light steady."\nNarrator: The shadow recoils.' was saved whole as the
 * character's line). Empty when the reply opens in the narrator's name.
 */
export function beforeNarratorLine(text: string): string {
  const label = new RegExp(`^\\s*${PLAYER_LINES.narrator}:`, 'imu').exec(text);
  return label === null ? text : text.slice(0, label.index);
}

/**
 * A line's location banners as the story model reads them: the place and where it is, as prose ("Harrowgate Customs
 * House, Harrowgate."). The banner is the app's mark of a scene change, never words for a model to copy (scen198:
 * "Narrator: [location: Harrowgate Customs House | Harrowgate]" closed a voice's turn). Twin of PlayerLines.py's
 * banners_as_prose.
 */
export function bannersAsProse(text: string): string {
  return text
    .split('\n')
    .map((line) => {
      const banner = /^\s*\[location:\s*(.+?)\s*\]\s*$/iu.exec(line);
      if (banner === null) return line;
      const parts = (banner[1] ?? '')
        .split('|')
        .map((part) => part.trim())
        .filter((part) => part !== '');
      return `${parts.join(', ')}.`;
    })
    .join('\n');
}

/**
 * A line's text without the narrator's markup, for speech and summaries (the operator: screens and
 * colours): `[screen: …]` and `[/screen]` lines go and their contents stay; a palette colour's tags go
 * and its words stay. Anything else in brackets is left as written.
 */
export function stripMarkup(text: string): string {
  const colours = PROMPT.markup.colours.join('|');
  return (
    text
      .split('\n')
      .filter((line) => !/^\s*\[(?:screen:[^\]]*|\/screen)\]\s*$/iu.test(line))
      // A location banner reads as its place (the operator: a scene's move shown as a banner).
      .map((line) =>
        line.replace(
          /^\s*\[location:\s*(.+?)\s*\]\s*$/iu,
          (_whole, inner: string) =>
            `${inner
              .split('|')
              .map((part) => part.trim())
              .filter((part) => part !== '')
              .join(', ')}.`,
        ),
      )
      .join('\n')
      .replace(new RegExp(`\\[(?:${colours})\\]([\\s\\S]*?)\\[\\/(?:${colours})\\]`, 'giu'), '$1')
  );
}

/** A banner's place, without where it is (`The Pale Tallow | Transit Levels, Desoleum` → `The Pale Tallow`). */
function bannerPlace(inner: string): string {
  return (inner.split('|')[0] ?? '').trim();
}

/**
 * A narration's location banner (its first line `[location: Place]`), matched to a wiki location by
 * name or alias, case aside: the same place map_step and the world use. Null without a banner.
 */
export function locationLine(
  text: string,
  locations: readonly { id: string; name: string; aliases?: readonly string[] }[],
): { name: string; location_id: string | null } | null {
  const first = text.split('\n').find((line) => line.trim() !== '') ?? '';
  const banner = /^\s*\[location:\s*(.+?)\s*\]\s*$/iu.exec(first);
  if (banner === null) return null;
  // `[location: Place | where it is]`: the place is what's matched.
  const place = bannerPlace(banner[1] ?? '');
  const said = place.toLowerCase();
  const found = locations.find((location) =>
    [location.name, ...(location.aliases ?? [])].some((name) => name.trim().toLowerCase() === said),
  );
  return { name: found?.name ?? place, location_id: found?.id ?? null };
}

/**
 * A narration without any `[location: X]` line that doesn't name the seat's current place (by name or
 * alias, case aside), checked at save: the banner is server truth (map_step's seat_location), and the
 * narrator once cited the old place (the operator, 2026-11-21). With no current place, every one goes.
 */
export function dropStaleLocation(text: string, current: { name: string; aliases?: readonly string[] } | null): string {
  const names = current === null ? [] : [current.name, ...(current.aliases ?? [])].map((name) => name.trim().toLowerCase());
  return text
    .split('\n')
    .filter((line) => {
      const banner = /^\s*\[location:\s*(.+?)\s*\]\s*$/iu.exec(line);
      return banner === null || names.includes(bannerPlace(banner[1] ?? '').toLowerCase());
    })
    .join('\n')
    .replace(/^\n+/u, '');
}
