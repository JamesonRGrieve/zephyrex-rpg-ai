// SPDX-License-Identifier: AGPL-3.0-or-later
// @vitest-environment node
import { describe, expect, it, vi } from 'vitest';

vi.mock('~/features/data/records', () => ({}));
vi.mock('~/features/data/playRecords', () => ({}));
vi.mock('~/features/data/cast', () => ({ PARTY_TAG: 'PC', useCast: () => ({}) }));
vi.mock('@zephyrex-rpg/wiki/features/data/records', () => ({}));
vi.mock('zephyrex', () => ({ useClient: () => ({}) }));
vi.mock('../characters/CharacterTile', () => ({ initials: () => '' }));

const { defaultParty, remapChoice, splitBanner, startTitle, strangersOf, PARTY_TAG } = await import('./CampaignStart');

const CAST = [
  { id: 'a', tags: [PARTY_TAG] },
  { id: 'b', tags: ['NPC'] },
  { id: 'c', tags: [PARTY_TAG, 'Navy'] },
];

describe('defaultParty', () => {
  it('is the player characters', () => {
    expect(defaultParty(CAST, null)).toEqual(['a', 'c']);
  });

  it('leaves out the one the person plays', () => {
    expect(defaultParty(CAST, 'a')).toEqual(['c']);
    expect(defaultParty(CAST, 'b')).toEqual(['a', 'c']);
  });
});

describe('startTitle', () => {
  it('names the campaign and the seat', () => {
    expect(startTitle('Solenne', null)).toBe('Solenne: you are the GM');
    expect(startTitle('Solenne', 'Gus Veridan')).toBe('Solenne: you play Gus Veridan');
  });
});

describe('remapChoice', () => {
  it('the seat and party move to the playthrough copies; an unmapped id stays', () => {
    const map = { a: 'a2', b: 'b2' };
    expect(remapChoice({ seat: 'player', playing: 'a', party: ['b', 'c'] }, map)).toEqual({
      seat: 'player',
      playing: 'a2',
      party: ['b2', 'c'],
    });
    expect(remapChoice({ seat: 'gm', playing: null, party: [] }, map)).toEqual({ seat: 'gm', playing: null, party: [] });
  });
});

describe('strangersOf', () => {
  // The operator, 2026-11-27: three prod starts of The Tavern Start were given a party from six other scenarios and a
  // seat from The Missing Merchant; remapChoice kept every id the copy did not make as it was.
  const map = { maelis: 'maelis-copy', brakka: 'brakka-copy', pregen: 'pregen-copy' };
  it('names the seat and party members the copy did not make, once each', () => {
    expect(strangersOf({ seat: 'player', playing: 'quentin', party: ['brakka', 'ilsa', 'quentin'] }, map)).toEqual([
      'quentin',
      'ilsa',
    ]);
  });
  it('finds none when everyone chosen was copied (the people of the scenario and the pregens picked)', () => {
    expect(strangersOf({ seat: 'player', playing: 'maelis', party: ['brakka', 'pregen'] }, map)).toEqual([]);
    expect(strangersOf({ seat: 'gm', playing: null, party: [] }, map)).toEqual([]);
  });
});

describe('splitBanner', () => {
  it("parts the opening's banner from its story, so the banner is its own record", () => {
    expect(splitBanner('[location: Saltmere]\n\nFog rolls in.')).toEqual(['[location: Saltmere]', 'Fog rolls in.']);
    expect(splitBanner('Fog rolls in.')).toEqual([null, 'Fog rolls in.']);
  });
});
