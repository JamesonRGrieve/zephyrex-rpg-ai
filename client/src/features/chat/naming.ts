// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * A person the party doesn't know by name is shown by how they look until any PC learns it (the operator,
 * 2026-11-25: "NPCs should have generic descriptions unless the player knows their name which gets replaced as
 * names are learned").
 *
 * Stored lines keep the real name, so a line already saved re-labels once the name is learned; the name gives way
 * to its description only where it is shown: captions, and the story history the model reads, so the narrator
 * never sees a name the party hasn't heard. Going the other way, a description the narrator writes is that person
 * (an alias), so what is stored names them. Pure; held to contract/naming-cases.json with ai_chat/Naming.py.
 */
import { type ActionPerson, shortNames } from './actionLines';
import { NAMING } from '~/contract';

/** One of the cast as the viewing party knows them: `known` when any PC in the chat's party knows the name. */
export interface NamedPerson {
  name: string;
  unnamed_as: string | null;
  known: boolean;
}

const ORDINALS = ['second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth'];
const ARTICLES = ['a', 'an', 'the'];

/** The second and later of a shared description, told apart: "a dockhand", "a second dockhand". */
function nth(described: string, count: number): string {
  const ordinal = ORDINALS[count - 2] ?? `${count}th`;
  const gap = described.indexOf(' ');
  const article = gap < 0 ? '' : described.slice(0, gap);
  const rest = gap < 0 ? '' : described.slice(gap + 1);
  if (ARTICLES.includes(article.toLowerCase()) && rest !== '')
    return `${article.toLowerCase() === 'the' ? 'the' : 'a'} ${ordinal} ${rest}`;
  return `${ordinal} ${described}`;
}

/**
 * Each person the party knows only by sight (by lower-case name) and the description they're shown by; when two
 * share one, the second and later carry an ordinal, in cast order, so the narrator and the parser can tell them
 * apart ("a dockhand", "a second dockhand").
 */
export function descriptions(cast: readonly NamedPerson[]): Map<string, string> {
  const out = new Map<string, string>();
  const counts = new Map<string, number>();
  for (const person of cast) {
    const described = (person.unnamed_as ?? '').trim();
    const name = person.name.trim().toLowerCase();
    if (person.known || described === '' || name === '' || out.has(name)) continue;
    // The wiki's "a stranger" says nothing: a name that is itself a description ("The Barkeep") is shown as itself
    // (the operator's Missing Merchant, 2026-12-11: "Called both the barkeep and the arrogant stranger 'a stranger'").
    if (described.toLowerCase() === NAMING.nothing_known && ARTICLES.includes(name.split(' ')[0] ?? '')) continue;
    const count = (counts.get(described.toLowerCase()) ?? 0) + 1;
    counts.set(described.toLowerCase(), count);
    out.set(name, count === 1 ? described : nth(described, count));
  }
  return out;
}

const escaped = (text: string): string => text.replace(/[.*+?^${}()|[\]\\]/gu, '\\$&');

/** A label as it opens a caption or sentence: its first letter upper case ("The hooded woman"). */
export function caption(text: string): string {
  return text.slice(0, 1).toUpperCase() + text.slice(1);
}

/** How a person is shown: their description while the party doesn't know their name, else the name. */
export function shownName(name: string, cast: readonly NamedPerson[]): string {
  return descriptions(cast).get(name.trim().toLowerCase()) ?? name;
}

const forms = (name: string): string[] => [name, ...shortNames(name)];

/**
 * A text with every name the party doesn't know (whole, first or last) given as that person's description,
 * capitalised where it opens a sentence, a line or a speech; a form a known person shares is left alone.
 */
/** Speech in quotes: what is said aloud, heard by whoever is there. */
const SPOKEN = /"[^"\n]*"|\u201c[^\u201d\n]*\u201d/gu;
function spoken(text: string): [number, number][] {
  return [...text.matchAll(SPOKEN)].map((match) => [match.index ?? 0, (match.index ?? 0) + match[0].length]);
}

/** A name said aloud (inside quotes) stays: it was heard (the operator, 2026-11-26: name discovery). */
export function shownText(text: string, cast: readonly NamedPerson[]): string {
  const shown = descriptions(cast);
  const names = cast.map((one) => one.name.trim());
  const known = new Set(names.filter((name) => !shown.has(name.toLowerCase())).flatMap(forms));
  const swaps = new Map<string, string>();
  for (const name of names) {
    const described = shown.get(name.toLowerCase()) ?? '';
    if (described === '') continue;
    for (const form of forms(name))
      if (form.trim() !== '' && !known.has(form) && !swaps.has(form)) swaps.set(form, described);
  }
  if (swaps.size === 0) return text;
  const alternatives = [...swaps.keys()].sort((a, b) => b.length - a.length).map(escaped);
  const pattern = new RegExp(`(, )?\\b(${alternatives.join('|')})\\b(,)?`, 'gu');
  const said = spoken(text);
  const whole = new Set(names.filter((name) => name !== ''));
  return text.replace(
    pattern,
    (all: string, lead: string | undefined, found: string, trail: string | undefined, start: number) => {
      const at = start + (lead ?? '').length;
      if (said.some(([open, close]) => open < at && at < close)) return all;
      // A first or last name followed by a capitalised word is part of another name ("Split" of the barkeep called
      // Split Antler Barkeep, in "The Split Antler"): left as it is.
      if (!whole.has(found) && /^[ \t]+[A-Z\u00c0-\u00de]/u.test(text.slice(at + found.length))) return all;
      const described = swaps.get(found) ?? found;
      // A name set beside a description of them ("The half-orc dockhand, Brannoc, wipes...") goes, not doubled
      // (build96's Tavern Start). Naming.py's twin.
      if (lead !== undefined && trail !== undefined && describes(text.slice(Math.max(0, start - 40), start), described))
        return '';
      const before = text.slice(0, at).replace(/[\s"“(*_]+$/u, '');
      // After a possessive the owner already says whose, so the description's article goes (scen183: "Ysolde Varrin's
      // the wet-cloaked rivermen"). Naming.py's twin.
      if (/['\u2019]s$/u.test(before) && text.slice(before.length, at).trim() === '')
        return `${lead ?? ''}${described.replace(/^(?:the|a|an)\s+/iu, '')}${trail ?? ''}`;
      const told = before === '' || '.!?:\n'.includes(before.slice(-1)) ? caption(described) : described;
      return `${lead ?? ''}${told}${trail ?? ''}`;
    },
  );
}

/** Whether `words` already tell a description's telling word ("dockhand", "half-orc": five letters or more). */
function describes(words: string, described: string): boolean {
  const told = new Set(words.toLowerCase().match(/[\w'-]+/gu) ?? []);
  return (described.toLowerCase().match(/[\w'-]+/gu) ?? []).some((word) => word.length >= 5 && told.has(word));
}

/**
 * People to read a reply against, each with their description among their aliases (as written and as a sentence
 * opens it), so "The hooded woman (to Quentin): ..." is stored as Delphine Halloway's line.
 */
export function describedPeople<P extends ActionPerson>(people: readonly P[], cast: readonly NamedPerson[]): P[] {
  const byName = new Map(cast.map((one) => [one.name.trim().toLowerCase(), one]));
  const shown = descriptions(cast);
  return people.map((person) => {
    const name = person.name.trim().toLowerCase();
    const described = (shown.get(name) ?? byName.get(name)?.unnamed_as ?? '').trim();
    const extra = described === '' ? [] : [described, caption(described)];
    return { ...person, aliases: [...new Set([...(person.aliases ?? []), ...extra])] };
  });
}

/**
 * Each person of the world as the party may name them, the twin of the server's WikiReads.naming_for: known when
 * any PC of the party knows of them (the wiki's known_names, `party`; the PCs know each other). Without that read
 * (null), everyone is known, as before.
 */
export function namingFor(
  entities: readonly { id: string; kind: string; name: string }[],
  party: readonly string[] | null,
): (NamedPerson & { id: string })[] {
  const knows = party === null ? null : new Set(party);
  return entities.flatMap((entity) => {
    if (entity.kind !== 'person' || entity.name === '') return [];
    const unnamedAs: unknown = Reflect.get(Object(entity), 'unnamed_as');
    return [
      {
        id: entity.id,
        name: entity.name,
        unnamed_as: typeof unnamedAs === 'string' && unnamedAs !== '' ? unnamedAs : null,
        known: knows === null || knows.has(entity.id),
      },
    ];
  });
}

/**
 * For the narrator, who voices everyone: each person the party knows only by sight, as shown and by name, so one can
 * give their name in speech; the template says how ({{people}}: one "- Description: name" a line). Empty when the
 * party knows everyone.
 */
export function hiddenNames(cast: readonly NamedPerson[], template: string): string {
  const shown = descriptions(cast);
  const byName = new Map(cast.map((one) => [one.name.trim().toLowerCase(), one.name.trim()]));
  const pairs = [...shown].map(([name, described]) => [caption(described), byName.get(name) ?? name] as const);
  const first = pairs[0];
  if (first === undefined) return '';
  // The first one shown, for the template's worked example (contract naming.$hidden_scen200).
  const [seen, named] = first;
  return template
    .replace('{{people}}', pairs.map(([one, name]) => `- ${one}: ${name}`).join('\n'))
    .replaceAll('{{example_shown}}', seen.slice(0, 1).toLowerCase() + seen.slice(1))
    .replaceAll('{{example_name}}', named);
}
