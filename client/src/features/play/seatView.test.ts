// SPDX-License-Identifier: AGPL-3.0-or-later
import type { SceneViewData } from '@zephyrex/vtt-play';
import { describe, expect, it } from 'vitest';
import { asSeat, seatTokenId, withoutTokens } from './seatView';

const token = (id: string, person: string | null, extra: { mine?: boolean; is_hidden?: boolean } = {}) => ({
  id,
  name: id,
  person_id: person,
  x: 0,
  y: 0,
  width: 1,
  height: 1,
  rotation: 0,
  is_hidden: extra.is_hidden ?? false,
  mine: extra.mine ?? false,
});

// The campaign's starter is its GM in the VTT's data: the plain view is the GM's, hidden tokens and all.
const gmView = {
  scene_id: 's',
  name: 'Saltmere',
  grid_size: 68,
  grid_distance: 5,
  grid_units: 'ft',
  gm: true,
  lit: true,
  tokens: [
    token('t-ansel', 'p-ansel', { mine: true }),
    token('t-silas', 'p-silas', { is_hidden: true }),
    token('t-mira', 'p-mira'),
  ],
  walls: [],
} as unknown as SceneViewData;

// The operator, 2026-12-08: "Why can I move every character on the map".
describe('seatView', () => {
  it("finds the seat's own token on the scene, and none when the seat isn't there", () => {
    expect(seatTokenId(gmView, 'p-ansel')).toBe('t-ansel');
    expect(seatTokenId(gmView, 'p-wynna')).toBeUndefined();
    expect(seatTokenId(gmView, null)).toBeUndefined();
  });

  it("draws a player's seat without the GM's controls or hidden tokens", () => {
    const seen = asSeat(gmView);
    expect(seen.gm).toBe(false);
    expect(seen.tokens.map((one) => one.id)).toEqual(['t-ansel', 't-mira']);
  });

  it('shows a seat with no token here the map and nobody on it', () => {
    const seen = withoutTokens(gmView);
    expect(seen.gm).toBe(false);
    expect(seen.tokens).toEqual([]);
  });
});
