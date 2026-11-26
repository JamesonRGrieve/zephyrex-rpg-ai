// SPDX-License-Identifier: AGPL-3.0-or-later
// @vitest-environment node
import { describe, expect, it, vi } from 'vitest';

vi.mock('@zephyrex/vtt-play', () => ({
  CampaignSeats: () => null,
  CharacterSheet: () => null,
  CurrentSceneTokens: () => null,
  DiceTray: () => null,
  SceneList: () => null,
}));

const { shortLine, whereabouts } = await import('./ContextPanel');

const cast = [
  { id: 'seat', name: 'Tessaly Kord', line: '' },
  { id: 'osk', name: 'Osk Halleran', line: '' },
  { id: 'rask', name: 'Rask', line: '' },
];
const entities = [
  { id: 'ship', kind: 'location', name: 'The Penitent Lantern', parent_id: null },
  { id: 'deckc', kind: 'location', name: 'Pilgrim Deck C', parent_id: 'ship' },
  { id: 'brig', kind: 'location', name: 'The Brig', parent_id: 'ship' },
  { id: 'seat', kind: 'person', name: 'Tessaly Kord', location_id: 'deckc' },
  { id: 'osk', kind: 'person', name: 'Osk Halleran', location_id: 'deckc' },
  { id: 'rask', kind: 'person', name: 'Rask', location_id: 'brig' },
];

describe('whereabouts', () => {
  it('the seat and whoever shares its place are here; the rest are elsewhere, with their place', () => {
    const { here, away } = whereabouts(cast, 'seat', entities, []);
    expect(here.map((one) => one.id)).toEqual(['seat', 'osk']);
    expect(away.map((one) => [one.member.id, one.place])).toEqual([['rask', 'The Brig']]);
  });
  it('with no places known, the story decides who is here', () => {
    const { here } = whereabouts(cast, 'seat', [], [{ speaker_id: 'rask', text: 'Up, both of you.' }]);
    expect(here.map((one) => one.id)).toEqual(['seat', 'rask']);
  });
  it("the VTT scene's tokens decide who is here, over the records and the story", () => {
    const { here, away } = whereabouts(cast, 'seat', entities, [], ['seat', 'rask']);
    expect(here.map((one) => one.id)).toEqual(['seat', 'rask']);
    expect(away.map((one) => one.member.id)).toEqual(['osk']);
  });
});

// The operator, 2026-11-26: "The right hand menu is very text-heavy": a person's line, in a few words.
describe('shortLine', () => {
  it('shortens a sheet line to level, people and class', () => {
    expect(shortLine('Level 1 Human Cleric, Acolyte background (SRD 5.2.1).')).toBe('Lv 1 Human Cleric');
    expect(shortLine('Level 3 Dwarf Fighter')).toBe('Lv 3 Dwarf Fighter');
  });
  it('keeps a short first clause, and drops a long one or none', () => {
    expect(shortLine('The barkeep, gruff and tired.')).toBe('The barkeep');
    expect(shortLine('A wandering scholar of forgotten tongues who never stays long anywhere')).toBe('');
    expect(shortLine('  ')).toBe('');
  });
});
