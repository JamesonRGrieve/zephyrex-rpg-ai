// @vitest-environment node
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import cases from '../../../../contract/map-step-cases.json';
import type { PlayerLine } from '~/features/chat/playerLines';
import { groupHeads, lineLeaves, mapQuestions, movers, sceneChanges, sceneQuestions, seatPlace } from './mapStep';

describe('the map step cases both twins run', () => {
  it('finds who moved: do lines with a movement word, never speech or narration', () => {
    expect(movers(cases.items as PlayerLine[])).toEqual(cases.movers);
    expect(movers(cases.no_movement_items as PlayerLine[])).toEqual([]);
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
