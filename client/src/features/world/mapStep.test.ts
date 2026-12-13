// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/map-step-cases.json';
import type { PlayerLine } from '~/features/chat/playerLines';
import type { DecideAnswer } from '~/features/decide/decide';
import { groupHeads, lineLeaves, mapQuestions, movers, sceneChanges, sceneQuestions, seatPlace, sureMoves } from './mapStep';

describe('the map step cases both twins run', () => {
  // scen198: the seat's walk to the Customs House, asked again after it landed, sent them back to the Lantern.
  it.each(cases.arrived_cases)('$name', (one) => {
    expect(Object.keys(mapQuestions(one.movers, one.persons, cases.locations).questions).sort()).toEqual(one.asked);
  });
  it.each(cases.sure_cases)('$name', (one) => {
    const { answers, level, sure } = one;
    const questions = 'questions' in one ? (one.questions as Record<string, { instructions: string }>) : {};
    expect(sureMoves(answers as unknown as Record<string, DecideAnswer>, cases.picks, level, questions)).toEqual(sure);
  });
  it('finds who moved: do lines with a movement word, never speech or narration', () => {
    expect(movers(cases.items as PlayerLine[])).toEqual(cases.movers);
    expect(movers(cases.no_movement_items as PlayerLine[])).toEqual([]);
    // Carrying something somewhere moves the carrier (scen176: the heron box carried back to the Lantern).
    expect(movers(cases.carry_items as PlayerLine[])).toEqual(cases.carry_movers);
  });
  it('asks each mover among real places, staying the fallback', () => {
    expect(mapQuestions(cases.movers, cases.persons, cases.locations)).toEqual({
      questions: cases.questions,
      picks: cases.picks,
      fallbacks: cases.fallbacks,
    });
  });
});

describe('where the seat is: the banner, server truth', () => {
  it.each(cases.seat_cases)('$name', ({ seat, moves, place }) => {
    expect(seatPlace(seat, cases.persons, cases.locations, moves)).toEqual(place);
  });
});

describe('scene moves (the operator, 2026-11-23: "the DM correctly moves people on the map")', () => {
  it.each(cases.scene_cases)('$name', ({ text, on_scene, seat, questions, answers, changes }) => {
    const asked = sceneQuestions(text, cases.scene_people, on_scene, seat);
    expect(Object.keys(asked)).toEqual(questions);
    expect(sceneChanges(answers, asked)).toEqual(changes);
  });
});

describe('groupHeads', () => {
  // The build83 suite, 2026-11-27: the story's goblins never matched "Hollowroot Goblins" (MapStep.group_heads).
  const goblins = { id: 'g', name: 'Hollowroot Goblins', person_kind: 'monster' };
  it('names a monster group by its head noun, plural and singular', () => {
    expect(groupHeads(goblins)).toEqual(['goblins', 'goblin']);
    expect(Object.keys(sceneQuestions('A goblin shrieks from the trees.', [goblins], [], null))).toEqual(['scene_g']);
  });
  it('gives a named person or a single monster none', () => {
    expect(groupHeads({ name: 'Brannoc Two-Fists', person_kind: 'npc' })).toEqual([]);
    expect(groupHeads({ name: 'Snikkit', person_kind: 'monster' })).toEqual([]);
  });
  // Run100's ysolde (2026-12-05): "The rivermen move forward as one" never named the npc group Ysolde's Rivermen.
  it('names a band of any kind by its head noun, a plural in -men too', () => {
    const rivermen = { id: 'r', name: "Ysolde's Rivermen", person_kind: 'npc' };
    expect(groupHeads(rivermen)).toEqual(['rivermen', 'riverman']);
    expect(groupHeads({ name: "The Magistrate's Boatmen", person_kind: 'npc' })).toEqual(['boatmen', 'boatman']);
    expect(groupHeads({ name: 'The Dockhands', person_kind: 'npc' })).toEqual(['dockhands', 'dockhand']);
    expect(Object.keys(sceneQuestions('The rivermen move forward as one, cudgels raised.', [rivermen], [], null))).toEqual([
      'scene_r',
    ]);
  });
  it('gives none to a name that is no band, or a head in -ss', () => {
    expect(groupHeads({ name: 'Sister Maelis Varn', person_kind: 'npc' })).toEqual([]);
    expect(groupHeads({ name: "The Ferryman's Mistress", person_kind: 'npc' })).toEqual([]);
    expect(groupHeads({ name: '', person_kind: 'npc' })).toEqual([]);
  });
});

describe('lineLeaves (contract map-step-cases leave_cases)', () => {
  it.each(cases.leave_cases)('$line', ({ line, leaves }) => {
    expect(lineLeaves(line)).toBe(leaves);
  });
});

describe('the town around the tavern', () => {
  const locations = [
    { id: 'harrowgate', name: 'Harrowgate', parent_id: null },
    { id: 'lantern', name: 'The Leaning Lantern', parent_id: 'harrowgate' },
    { id: 'customs', name: 'Harrowgate Customs House', parent_id: 'harrowgate' },
  ];
  const persons = [{ id: 'f', name: 'Fennick Quill', location_id: 'lantern' }];
  it('is offered only when the line leaves, or names it', () => {
    const ducking = mapQuestions(
      [{ id: 'f', action: 'ducks under the table, looking for the nearest way out.' }],
      persons,
      locations,
    );
    expect(Object.keys(ducking.picks.f ?? {})).not.toContain('Harrowgate');
    const naming = mapQuestions([{ id: 'f', action: 'walks down the street to Harrowgate proper.' }], persons, locations);
    expect(Object.keys(naming.picks.f ?? {})).toContain('Harrowgate');
  });
});
