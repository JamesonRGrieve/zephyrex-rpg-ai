// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * A fight in the VTT's initiative order (rpg_combat): whose turn it is, an AI-run combatant's turn taken
 * by the decision model among the VTT's own options (POST /v1/ai_chat/combat_turn, Parity), and the turn
 * passed on. Mechanics are the VTT's: the result is its take_combat_action answer, never the model's.
 */
import { csrfHeaders } from '@zephyrex/auth/lib/session';

export interface Combatant {
  id: string;
  name: string;
  personId: string | null;
  defeated: boolean;
}

export interface Encounter {
  id: string;
  running: boolean;
  round: number;
  currentId: string | null;
  combatants: Combatant[];
}

async function post(path: string, body: unknown): Promise<unknown> {
  const response = await fetch(`/api/v1/${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders('POST') },
    body: JSON.stringify(body),
  }).catch(() => null);
  if (response === null || !response.ok) return null;
  return response.json().catch(() => null);
}

/** The encounter as the VTT answers it, or null. */
export function readEncounter(raw: unknown): Encounter | null {
  const at = (key: string) => Reflect.get(Object(raw), key);
  const id = at('id');
  if (typeof id !== 'string') return null;
  const combatants = (Array.isArray(at('combatants')) ? (at('combatants') as unknown[]) : []).flatMap((one) => {
    const of = (key: string) => Reflect.get(Object(one), key);
    const cid = of('id');
    if (typeof cid !== 'string') return [];
    const person = of('person_id');
    const name = of('name');
    return [
      {
        id: cid,
        name: typeof name === 'string' ? name : 'Someone',
        personId: typeof person === 'string' ? person : null,
        defeated: of('is_defeated') === true,
      },
    ];
  });
  const current = at('current_combatant_id');
  return {
    id,
    running: at('status') === 'running',
    round: typeof at('round') === 'number' ? (at('round') as number) : 0,
    currentId: typeof current === 'string' ? current : null,
    combatants,
  };
}

/** The campaign's fight in progress, or null. */
export async function currentEncounter(campaignId: string): Promise<Encounter | null> {
  const answer = await post('encounter/current', { current: { campaign_id: campaignId } });
  const encounter = readEncounter(Reflect.get(Object(answer), 'encounter'));
  return encounter !== null && encounter.running ? encounter : null;
}

/** The turn passed to the next combatant; the encounter after, or null. */
export async function nextTurn(encounterId: string): Promise<Encounter | null> {
  return readEncounter(Reflect.get(Object(await post(`encounter/${encounterId}/next`, { control: {} })), 'encounter'));
}

export interface CombatTurn {
  acted: boolean;
  reason: string;
  targetIds: string[];
  result: Record<string, unknown> | null;
}

/** An AI-run combatant's turn, decided among the VTT's options and taken by the VTT; null on any failure. */
export async function combatTurn(
  chatId: string,
  encounterId: string,
  personId: string,
  /** The person's own line, when it is their turn: which of the VTT's options it describes is read from it. */
  lineId?: string,
): Promise<CombatTurn | null> {
  const answer = Reflect.get(
    Object(
      await post('ai_chat/combat_turn', {
        combat_turn: {
          chat_id: chatId,
          encounter_id: encounterId,
          person_id: personId,
          ...(lineId === undefined ? {} : { line_id: lineId }),
        },
      }),
    ),
    'combat_turn',
  );
  if (answer === undefined || answer === null) return null;
  const result = Reflect.get(Object(answer), 'result');
  const reason = Reflect.get(Object(answer), 'reason');
  const targets = Reflect.get(Object(answer), 'target_ids');
  return {
    acted: Reflect.get(Object(answer), 'acted') === true,
    targetIds: Array.isArray(targets) ? targets.filter((one): one is string => typeof one === 'string') : [],
    reason: typeof reason === 'string' ? reason : '',
    result: result !== null && typeof result === 'object' ? (result as Record<string, unknown>) : null,
  };
}

/** The VTT's result as a roll line: who did it, to whom, the roll, the hit and the damage. */
export function combatLine(actor: string, targets: readonly string[], result: Record<string, unknown> | null): string {
  if (result === null) return `${actor} holds.`;
  // A healing spell (the VTT's slots, 12e8acb): what it restored, never a hit or a miss.
  if (typeof result.healed === 'number') {
    const who = targets.join(', ') || 'themselves';
    const now = typeof result.target_hp === 'number' ? `; ${result.target_hp} HP now` : '';
    return `${actor} heals ${who}: ${result.healed} HP restored${now}.`;
  }
  // A save spell (the VTT's cantrips, bc54aa7): the target rolls against the caster's DC; the roll is theirs.
  if (typeof result.save_ability === 'string' && typeof result.save_dc === 'number') {
    const who = targets.join(', ') || 'the target';
    const total = typeof result.total === 'number' ? result.total : result.roll;
    const rolled = typeof total === 'number' ? `, rolled ${total}` : '';
    const ability = `${result.save_ability.charAt(0).toUpperCase()}${result.save_ability.slice(1)}`;
    const dealt = typeof result.damage === 'number' && result.damage > 0 ? `, ${result.damage} damage` : '';
    const hpLeft = typeof result.target_hp === 'number' && dealt !== '' ? `; ${result.target_hp} HP left` : '';
    const fell = result.target_defeated === true ? '; down' : '';
    return `${actor} casts at ${who}: ${ability} save against DC ${result.save_dc}${rolled}: ${result.saved === true ? 'saved' : 'failed'}${dealt}${hpLeft}${fell}.`;
  }
  const roll = result.roll;
  const rolled = typeof roll === 'number' ? ` (rolled ${roll})` : '';
  const whom = targets.length > 0 ? ` ${targets.join(', ')}` : '';
  const hit = result.hit === true;
  const damage = typeof result.damage === 'number' && hit ? `, ${result.damage} damage` : '';
  const left = typeof result.target_hp === 'number' && hit ? `; ${result.target_hp} HP left` : '';
  const down = result.target_defeated === true ? '; down' : '';
  return `${actor} attacks${whom}${rolled}: ${hit ? 'hit' : 'miss'}${damage}${left}${down}.`;
}

/**
 * The roll line for a person's turn the VTT resolved nothing for (their line named none of their actions, or the VTT
 * refused the turn), so the narration that answers it tells no blow landing (build94's suite, The Crypt of the Pale
 * Bishop: ten mace swings the VTT never rolled, each narrated as crushing the ghoul's skull).
 */
export function unresolvedLine(actor: string): string {
  return `${actor}'s attempt matches nothing the VTT can resolve in this fight: no blow is struck.`;
}

/**
 * What a roll line adds while the person's line waits for their turn (others before them in the order act first):
 * their move hasn't happened, so the narration of another's turn never lands it (run103's Tavern Start, chat 598cc53c:
 * the watchman's turn was told as Fennick's pommel blow felling him, 11 of 11 HP in the VTT, and the fight was read as
 * over before Fennick's turn came; every encounter that night ended in round 1).
 */
export function waitingLine(actor: string): string {
  // A fact, not an ask: "waits for their own turn" was echoed by the narrator as "I'll wait for your action" (run104's
  // chaos, chat 927c5de3).
  return `${actor} has not acted yet this round.`;
}

/** Whose turn it is, when the AI runs them (`aiRuns` of their person) and they're still standing. */
export function aiTurn(encounter: Encounter, aiRuns: (personId: string) => boolean): Combatant | null {
  const now = encounter.combatants.find((one) => one.id === encounter.currentId);
  if (now === undefined || now.defeated || now.personId === null || !aiRuns(now.personId)) return null;
  return now;
}

/**
 * Whether the story line at `leafId` starts a fight (Parity's combat_check): the decision model judges, and
 * on yes the VTT starts the encounter with everyone on the scene, rolls initiative and begins round 1.
 * Null on any failure (an older server has no such route).
 */
/**
 * Why a fight the story started didn't start (the VTT's own reason, e.g. "No character to roll for"), for the
 * person; null when nothing needs saying (it started, no fight was called for, one is already running or just ended, or the
 * decision model gave nothing, which is said on its own).
 */
export function fightRefusal(check: { started: boolean; reason: string } | null): string | null {
  // Only the VTT refusing a fight the story started is said ("the VTT couldn't start the fight: ...", "the VTT opened
  // no fight"). Every other answer is no fight at all: narrative play, no foe on the scene, not sure enough (the
  // operator's narrative chat, 2026-12-04: "It tried to start a fight in narrative mode ... I got the cannot start
  // popup").
  if (check === null || check.started) return null;
  return check.reason.startsWith('the VTT') ? check.reason : null;
}

export async function combatCheck(
  chatId: string,
  leafId: string,
  /** The line the telling follows (an AI turn's roll): the fight's end is read over all of it (BLL_AI_Combat.telling). */
  sinceId?: string,
): Promise<{ started: boolean; encounterId: string | null; reason: string } | null> {
  const asked = { chat_id: chatId, leaf_id: leafId, ...(sinceId === undefined ? {} : { since_id: sinceId }) };
  const answer = Reflect.get(Object(await post('ai_chat/combat_check', { combat_check: asked })), 'combat_check');
  if (answer === undefined || answer === null) return null;
  const id = Reflect.get(Object(answer), 'encounter_id');
  const reason = Reflect.get(Object(answer), 'reason');
  return {
    started: Reflect.get(Object(answer), 'started') === true,
    encounterId: typeof id === 'string' ? id : null,
    reason: typeof reason === 'string' ? reason : '',
  };
}
