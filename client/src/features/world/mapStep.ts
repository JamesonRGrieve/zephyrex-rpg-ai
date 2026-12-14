// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The map follows the story (the operator, 2026-11-21): after a round, each person whose do line
 * moves them (a movement word) is asked where they now are, among real places only: stay, around
 * where they are, and any place the line names (worldTick's options). No movement, no model call.
 * Pure, and held to contract/map-step-cases.json with ai_chat/MapStep.py.
 */
import { MAP_STEP } from '~/contract';
import type { DecideAnswer, DecideQuestion } from '~/features/decide/decide';
import type { PlayerLine } from '~/features/chat/playerLines';
import { type Clock, type TickLocation, tickOptions } from './worldTick';

/** Each person whose do lines move them, with what they did (their do lines joined). */
export function movers(items: readonly PlayerLine[]): { id: string; action: string }[] {
  const found = new Map<string, string[]>();
  for (const item of items) {
    if (item.kind !== 'do' || item.speaker_id === null) continue;
    const words = item.text.toLowerCase().split(/[^\p{L}']+/u);
    if (!MAP_STEP.movement_words.some((word) => words.includes(word))) continue;
    found.set(item.speaker_id, [...(found.get(item.speaker_id) ?? []), item.text]);
  }
  return [...found].map(([id, actions]) => ({ id, action: actions.join(' ') }));
}

/**
 * Whether a line leaves the place it is in: an exit phrase, its words in order, not followed by one of
 * exit_not_before (contract map_step.$exit_not_before), as the server's line_leaves.
 */
export function lineLeaves(line: string): boolean {
  const words = line.toLowerCase().match(/[\p{L}\p{N}_']+/gu) ?? [];
  const never = MAP_STEP.exit_not_before.map((one) => one.split(/\s+/));
  return MAP_STEP.exit_words.some((one) => {
    const phrase = one.split(/\s+/);
    for (let start = 0; start + phrase.length <= words.length; start += 1) {
      if (!phrase.every((word, at) => words[start + at] === word)) continue;
      const after = words.slice(start + phrase.length);
      if (!never.some((not) => not.every((word, at) => after[at] === word))) return true;
    }
    return false;
  });
}

/** One question per mover, what each option picks (a location id), and staying as the fallback. */
export function mapQuestions(
  moving: readonly { id: string; action: string }[],
  persons: readonly { id: string; name: string; location_id?: string | null }[],
  locations: readonly TickLocation[],
): {
  questions: Record<string, DecideQuestion>;
  picks: Record<string, Record<string, string>>;
  fallbacks: Record<string, string | null>;
} {
  const real = new Map(locations.map((location) => [location.id, location]));
  const clock: Clock = { day: 1, time: '00:00' };
  const questions: Record<string, DecideQuestion> = {};
  const picks: Record<string, Record<string, string>> = {};
  const fallbacks: Record<string, string | null> = {};
  for (const mover of moving) {
    const person = persons.find((one) => one.id === mover.id);
    if (person === undefined) continue;
    const here = person.location_id ?? null;
    // A place that holds the one they're in is offered only when the line leaves (contract map_step.exit_words), as
    // the server's map_questions (1348afd: climbing the stairs was taken as moving to the manor that holds them).
    const holding = new Set<string>();
    for (let at = here === null ? undefined : real.get(here); at?.parent_id && !holding.has(at.parent_id);) {
      holding.add(at.parent_id);
      at = real.get(at.parent_id);
    }
    // Unless the line names it (build90's suite, The Haunted Manor: "walks down the drive to Hollin's End" from the
    // manor in it could only stay).
    const action = mover.action.toLowerCase();
    const leaves = lineLeaves(action);
    const named = (id: string) => {
      const name = (real.get(id)?.name ?? '').toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      return name !== '' && new RegExp(`(?<![\\p{L}\\p{N}_'])${name}(?![\\p{L}\\p{N}_'])`, 'u').test(action);
    };
    const options = tickOptions({ ...person, routine: null, motivations: [mover.action] }, locations, clock).filter(
      (id) => leaves || !holding.has(id) || named(id),
    );
    // Already where their own line takes them: arrived, asked nothing (contract map-step-cases.$arrived).
    const placeName = (id: string) => real.get(id)?.name ?? '';
    if (
      here !== null &&
      namesPlace(action, placeName(here)) &&
      !options.some((id) => id !== here && namesPlace(action, placeName(id)))
    )
      continue;
    if (options.length < (here === null ? 1 : 2)) continue;
    const labels: Record<string, string> = {};
    // Each place said with what the world says of it, or its name, as the server's map_questions (scen106: "slips
    // into the strongroom" moved Pip to the undercroft under it, from three bare names).
    const described: Record<string, string> = {};
    for (const id of options) {
      const place = real.get(id)?.name ?? id;
      const parentId = id === here ? real.get(id)?.parent_id : null;
      const parent = parentId ? real.get(parentId) : undefined;
      const shown =
        parent === undefined
          ? place
          : MAP_STEP.stay_within.replaceAll('{{place}}', place).replaceAll('{{parent}}', parent.name);
      let label = id === here ? `Stay at ${shown}` : place;
      for (let count = 2; label in labels; count += 1) label = `${place} (${count})`;
      labels[label] = id;
      described[label] = real.get(id)?.summary?.trim() || place;
    }
    questions[mover.id] = {
      type: 'choice',
      instructions: MAP_STEP.instructions.replaceAll('{{name}}', person.name).replaceAll('{{action}}', mover.action),
      criteria: described,
    };
    picks[mover.id] = labels;
    fallbacks[mover.id] = here;
  }
  return { questions, picks, fallbacks };
}

/**
 * Where the seat's character is after the round's moves, and whether this round moved them: the
 * banner's place (the operator, 2026-11-21: "It got the location change wrong again, it cited the old
 * location"). Server truth, never the narrator's word. Null place when the seat has no location.
 */
export function seatPlace(
  seatId: string | null,
  persons: readonly { id: string; location_id: string | null }[],
  locations: readonly { id: string; name: string; parent_id?: string | null }[],
  moves: readonly { person_id: string; from: string | null; to: string }[],
): { seat_location: { id: string; name: string; chain: string[] } | null; seat_moved: boolean } {
  if (seatId === null) return { seat_location: null, seat_moved: false };
  const own = moves.filter((move) => move.person_id === seatId);
  const last = own.at(-1);
  const at = last?.to ?? persons.find((person) => person.id === seatId)?.location_id ?? null;
  const place = at === null ? undefined : locations.find((location) => location.id === at);
  return {
    seat_location: place === undefined ? null : { id: place.id, name: place.name, chain: placeChain(place, locations) },
    seat_moved: own.some((move) => move.from !== move.to),
  };
}

/** A place's chain up to its top (the operator, 2026-11-23: fully qualified locations), nearest first. */
export function placeChain(
  place: { id: string; parent_id?: string | null },
  locations: readonly { id: string; name: string; parent_id?: string | null }[],
): string[] {
  const byId = new Map(locations.map((location) => [location.id, location]));
  const chain: string[] = [];
  const seen = new Set([place.id]);
  let parent = place.parent_id ?? null;
  while (parent !== null && byId.has(parent) && !seen.has(parent)) {
    seen.add(parent);
    const above = byId.get(parent);
    if (above === undefined) break;
    chain.push(above.name);
    parent = above.parent_id ?? null;
  }
  return chain;
}

const SCENE = MAP_STEP.scene;

/** Who a scene question may be about: a name, its aliases, and for a group its kind. */
interface Nameable {
  name: string;
  aliases?: readonly string[];
  kind?: string | null;
  person_kind?: string | null;
}

/**
 * A group's head noun, plural and singular: "Hollowroot Goblins" is named by "goblins" or "a goblin" (the build83 suite,
 * 2026-11-27: the story's goblins never matched the group, so the ambush's foes were never asked onto the scene). A group
 * is a monster whose name ends in a plural, or anyone whose name reads as a band ("Ysolde's Rivermen", "The Magistrate's
 * Boatmen": run100's ysolde, 2026-12-05, "The rivermen move forward as one" never named the npc group, so it fought on
 * the party's side). A plural in -men is one too ("rivermen", "a riverman"). The twin of MapStep.group_heads.
 */
export function groupHeads(person: Nameable): string[] {
  const words = person.name.split(/\s+/u).filter((word) => word !== '');
  const head = words.length > 1 ? (words.at(-1) ?? '').toLowerCase() : '';
  const monster = person.kind === 'monster' || person.person_kind === 'monster';
  const band = (words[0] ?? '').toLowerCase() === 'the' || words.slice(0, -1).some((word) => /['\u2019]s$/u.test(word));
  if (!(monster || band) || head.length < 4) return [];
  if (head.endsWith('men')) return [head, `${head.slice(0, -3)}man`];
  if (!head.endsWith('s') || head.endsWith('ss')) return [];
  return [head, head.endsWith('ies') ? `${head.slice(0, -3)}y` : head.slice(0, -1)];
}

function named(text: string, person: Nameable): boolean {
  const lowered = text.toLowerCase();
  const names = [person.name, ...(person.aliases ?? [])];
  // A leading article is no part of the name ("The Bloated Drowned Thing" is "a bloated drowned thing"): MapStep._named.
  const bare = names.map((name) => name.replace(/^(?:the|a|an)\s+/iu, ''));
  return [...names, ...bare, ...groupHeads(person)].some((name) => {
    const bare = name.trim().toLowerCase();
    if (bare === '') return false;
    const escaped = bare.replace(/[.*+?^${}()|[\]\\]/gu, '\\$&');
    return new RegExp(`(?<![\\w'])${escaped}(?![\\w'])`, 'u').test(lowered);
  });
}

/**
 * One question per person the round's lines name (the seat's own character aside: the player moves them):
 * on the scene, whether they're still here; off it, whether they've arrived (the operator, 2026-11-23:
 * "the DM correctly moves people on the map"). None named, none.
 */
export function sceneQuestions(
  text: string,
  people: readonly ({ id: string } & Nameable)[],
  onScene: readonly string[],
  seat: string | null,
): Record<string, { type: 'choice'; instructions: string; criteria: Record<string, string> }> {
  const here = new Set(onScene);
  const questions: Record<string, { type: 'choice'; instructions: string; criteria: Record<string, string> }> = {};
  for (const person of people) {
    if (person.id === seat || !named(text, person)) continue;
    const present = here.has(person.id);
    questions[`scene_${person.id}`] = {
      type: 'choice',
      instructions: (present ? SCENE.stay_question : SCENE.arrive_question).replaceAll('{{name}}', person.name),
      criteria: Object.fromEntries(
        (present ? [SCENE.stays, SCENE.leaves] : [SCENE.arrives, SCENE.absent]).map((option) => [
          option,
          SCENE.meanings[option as keyof typeof SCENE.meanings],
        ]),
      ),
    };
  }
  return questions;
}

/** The scene moves the answers make: {person_id, change: "left" | "arrived"}; staying is none. */
export function sceneChanges(
  answers: Readonly<Record<string, unknown>> | null,
  questions: Readonly<Record<string, unknown>>,
): { person_id: string; change: 'left' | 'arrived' }[] {
  const changes: { person_id: string; change: 'left' | 'arrived' }[] = [];
  for (const key of Object.keys(questions)) {
    const choice: unknown = Reflect.get(Object(answers?.[key]), 'choice');
    const personId = key.replace(/^scene_/u, '');
    if (choice === SCENE.leaves) changes.push({ person_id: personId, change: 'left' });
    else if (choice === SCENE.arrives) changes.push({ person_id: personId, change: 'arrived' });
  }
  return changes;
}

const placeWords = (text: string): string[] => text.toLowerCase().match(/[a-z0-9']+/gu) ?? [];

/**
 * Whether a line names a place: its whole name, or two of its words together ("the Customs House" for "Harrowgate
 * Customs House"), case aside. MapStep.names_place.
 */
export function namesPlace(text: string, place: string): boolean {
  const told = ` ${placeWords(text).join(' ')} `;
  const words = placeWords(place);
  if (words.length === 0 || words[0] === 'stay') return false;
  // Small words make no span: "of the" names no place.
  const small = new Set(['the', 'a', 'an', 'of', 'at', 'in', 'on', 'to', 'and', 'by']);
  const pairs = words.slice(0, -1).map((word, at) => [word, words[at + 1]] as const);
  const spans = [
    words.join(' '),
    ...pairs.filter(([first, second]) => !small.has(first) && !small.has(second)).map((pair) => pair.join(' ')),
  ];
  return spans.some((span) => told.includes(` ${span} `));
}

/**
 * The answers a mover acts on: one below the level (contract decide_certainty "map_step: move") is dropped, so they
 * stay, as the server's sure_moves (scen106: "slips through the warehouse doors" moved to The Leaning Lantern at 0.37
 * of three), unless the mover's own line names the place chosen (scen190: "goes the three streets down to the Customs
 * House on the quay" chose the Customs House at 0.56, and stayed), and then it is sure. Answers to anything but a mover's
 * question pass.
 */
export function sureMoves(
  answers: Readonly<Record<string, DecideAnswer | null>> | null,
  picks: Readonly<Record<string, Readonly<Record<string, string>>>>,
  level: number,
  questions: Readonly<Record<string, { instructions?: string }>> = {},
): Record<string, DecideAnswer | null> {
  const sure: Record<string, DecideAnswer | null> = {};
  for (const [key, one] of Object.entries(answers ?? {})) {
    const probability = one !== null && 'probability' in one ? one.probability : undefined;
    const choice = one !== null && 'choice' in one ? one.choice : '';
    const asked = key in questions ? (questions[key].instructions ?? '') : '';
    if (key in picks && typeof probability === 'number' && probability < level) {
      if (!namesPlace(asked, choice)) continue;
      // Kept as sure, past every bar after this one (scen203, 2026-12-14: the Customs House at 0.42, kept here, then
      // dropped by tickMoves' world_tick certainty of 0.5, and the seat stayed at the Lantern).
      sure[key] = { ...(one as DecideAnswer), probability: 1 } as DecideAnswer;
      continue;
    }
    sure[key] = one;
  }
  return sure;
}
