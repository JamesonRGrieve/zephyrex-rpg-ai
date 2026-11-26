// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * What the seat does from the map and the right-hand panel, as the action line it writes in the chat (the operator,
 * 2026-11-26: "The PC should be able to move, interact and loot via the vtt screen as well as the right hand menu …
 * Right click interact in the vtt should trigger action lines in the chat as if typed"). Each line is a do line of
 * the seat's, without its name (the chat names the speaker), sent the way a typed line is.
 */

/** What was right-clicked (or long-pressed) on the map, as the VTT's menu reports it. */
export interface MapTarget {
  kind: 'token' | 'item' | 'feature' | 'square';
  id?: string;
  name?: string;
  personId?: string;
}

/** One of the map menu's choices: its label, the action line it writes, and whether it picks the item up first. */
export interface MapChoice {
  label: string;
  line: string;
  pickUp?: boolean;
}

const named = (target: MapTarget, fallback: string) => (target.name ?? '').trim() || fallback;

/** The seat's choices for a map target: people, items and features; none for the seat's own token or a bare square
 * (the VTT adds "Move here" and "Details" itself). */
export function mapChoices(target: MapTarget, seatPersonId: string | null): MapChoice[] {
  if (seatPersonId === null) return [];
  if (target.kind === 'token') {
    if (target.personId === seatPersonId) return [];
    const who = named(target, 'them');
    return [
      { label: `Talk to ${who}`, line: `turns to ${who} to talk.` },
      { label: `Examine ${who}`, line: `looks ${who} over carefully.` },
      { label: `Attack ${who}`, line: `attacks ${who}.` },
    ];
  }
  if (target.kind === 'item') {
    const what = named(target, 'it');
    return [
      { label: `Pick up ${what}`, line: `picks up the ${what}.`, pickUp: true },
      { label: `Examine ${what}`, line: `examines the ${what}.` },
    ];
  }
  if (target.kind === 'feature') {
    const what = named(target, 'it');
    return [
      { label: `Examine ${what}`, line: `examines the ${what}.` },
      { label: `Use ${what}`, line: `uses the ${what}.` },
    ];
  }
  return [];
}

/** The line for an item taken in the right-hand panel's Loot. */
export function takenLine(item: { name: string; quantity?: number | null }): string {
  const count = item.quantity ?? 1;
  return count > 1 ? `picks up ${count} ${item.name}.` : `picks up the ${item.name}.`;
}

/** The line for an action in the right-hand panel's Inventory. */
export function inventoryLine(action: {
  kind: 'drop' | 'give' | 'use';
  item: { name: string };
  to?: { name: string } | null;
}): string {
  if (action.kind === 'drop') return `drops the ${action.item.name}.`;
  if (action.kind === 'give') return `hands ${action.to?.name ?? 'them'} the ${action.item.name}.`;
  return `uses the ${action.item.name}.`;
}
