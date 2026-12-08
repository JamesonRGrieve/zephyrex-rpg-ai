// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The map as a player's seat sees it (the operator, 2026-12-08: "Why can I move every character on the map, why do
 * the character positions make no sense"). The account that starts a campaign is its GM in the VTT's data, while the
 * story's GM is the AI, so the scene's plain view is the GM's: every token, hidden ones too, all of them draggable.
 * A seat at a PC asks the view through its own token (the VTT's sight: only what that token perceives), and draws
 * it as a player: only its own tokens move, and a hidden token stays hidden.
 */
import type { SceneViewData } from '@zephyrex/vtt-play';

/** The token the seat sees through: its person's token on this scene, else none (the seat isn't here). */
export function seatTokenId(view: SceneViewData, seatPersonId: string | null): string | undefined {
  if (seatPersonId === null) return undefined;
  return view.tokens.find((one) => one.person_id === seatPersonId)?.id;
}

/** The view drawn for a player's seat: never the GM's controls, and no hidden token but the seat's own. */
export function asSeat(view: SceneViewData): SceneViewData {
  return { ...view, gm: false, tokens: view.tokens.filter((one) => one.mine || !one.is_hidden) };
}

/** What a seat with no token on this scene sees: the map and its things, nobody on it (as the VTT answers a player
 * of the campaign with no token here). */
export function withoutTokens(view: SceneViewData): SceneViewData {
  return { ...view, gm: false, tokens: [] };
}
