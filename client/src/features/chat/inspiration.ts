// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Inspiration for excellent in-canon roleplay (the operator, 2026-11-30: "We need a mechanic for inspiration for
 * excellent in-canon rp"). The rule and the state are the VTT's (SRD 5.2 Heroic Inspiration: a player character's, at
 * most one, spent to reroll a die of their latest test); the server judges a seat's line with the decision model and
 * has the VTT grant it (POST /v1/ai_chat/inspiration_check), and spends it through the VTT (spend_inspiration).
 */
import { csrfHeaders } from '@zephyrex/auth/lib/session';

/** The VTT's inspiration state: its name ("Heroic Inspiration"), whether held, and whether it can be spent now. */
export interface InspirationState {
  name: string;
  held: boolean;
  canSpend: boolean;
}

/** A test result's inspiration state, or null where the system has none. */
export function inspirationOf(value: unknown): InspirationState | null {
  if (value === null || typeof value !== 'object') return null;
  const name = Reflect.get(value, 'name');
  return {
    name: typeof name === 'string' && name !== '' ? name : 'Inspiration',
    held: Reflect.get(value, 'held') === true,
    canSpend: Reflect.get(value, 'can_spend') === true,
  };
}

async function post(path: string, envelope: string, body: Record<string, unknown>): Promise<unknown> {
  const response = await fetch(`/api/v1/ai_chat/${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders('POST') },
    body: JSON.stringify({ [envelope]: body }),
  }).catch(() => null);
  if (response === null || !response.ok) return null;
  return Reflect.get(Object(await response.json().catch(() => null)), envelope) ?? null;
}

/** The seat's line at `leafId` judged for inspiration: what the VTT now holds, when it was granted; else null. */
export async function checkInspiration(
  chatId: string,
  leafId: string,
  characterId: string,
): Promise<InspirationState | null> {
  const answer = await post('inspiration_check', 'inspiration_check', {
    chat_id: chatId,
    leaf_id: leafId,
    character_id: characterId,
  });
  if (answer === null || Reflect.get(Object(answer), 'granted') !== true) return null;
  return inspirationOf(Reflect.get(Object(answer), 'inspiration')) ?? { name: 'Inspiration', held: true, canSpend: false };
}

/** Inspiration spent on `personId`'s latest test: the test as it now stands (the VTT's), or null when refused. */
export async function spendInspiration(personId: string, testId: string): Promise<Record<string, unknown> | null> {
  const answer = await post('spend_inspiration', 'spend_inspiration', { person_id: personId, test_id: testId });
  const test = Reflect.get(Object(answer), 'test');
  return test !== null && typeof test === 'object' ? (test as Record<string, unknown>) : null;
}
