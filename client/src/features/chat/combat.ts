// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * A fight in the VTT's initiative order (rpg_combat): whose turn it is, an AI-run combatant's turn taken
 * by the decision model among the VTT's own options (POST /v1/ai_chat/combat_turn, Parity), and the turn
 * passed on. Mechanics are the VTT's: the result is its take_combat_action answer, never the model's.
 */
import { csrfHeaders } from '@zephyrex/auth/lib/session';
import { caption, type NamedPerson, shownName } from './naming';

export interface Combatant {
  id: string;
  name: string;
  personId: string | null;
  defeated: boolean;
  /** Its stance toward the party in this fight (friendly, neutral, hostile), as the VTT gives it; null if unsaid. */
  disposition?: string | null;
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
    const disposition = of('disposition');
    return [
      {
        id: cid,
        name: typeof name === 'string' ? name : 'Someone',
        personId: typeof person === 'string' ? person : null,
        defeated: of('is_defeated') === true,
        disposition: typeof disposition === 'string' ? disposition : null,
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

/**
 * Whether the person's fight turn is a skill check: their line names none of their fight actions (a bluff, a grab, a
 * palmed die) and the page can roll one (scen198's fennick, 2026-12-13: three such lines mid-brawl came back
 * "matches nothing the VTT can resolve" with no roll, and the story invented each outcome). A calm line ("no attack":
 * a word, a bargain) is one too when the roll gate asks for a check (scen201, 2026-12-14: Fennick's "let me buy you a
 * drink" to the brawling half-orc was gated Persuasion, and his read of the hooded woman Insight, and both were told
 * with no roll). With no check asked, the calm line is told as before.
 */
export function asksCheck(own: Pick<CombatTurn, 'reason'> | null, canCheck: boolean): boolean {
  return own !== null && (own.reason === 'the line describes no action' || own.reason === 'no attack') && canCheck;
}

/**
 * The strike question's options: the action's targets as the party knows them (the operator, 2026-12-04: "The target
 * selector in action/speak shows true names not present aliases"), so a name no PC has learned never enters the story.
 */
export function strikeOptions(choices: readonly string[], cast: readonly NamedPerson[]): string[] {
  return choices.map((one) => caption(shownName(one, cast)));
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
  /** With "which target": whom the line's action can be aimed at, by name, foes first. */
  choices: string[];
  /** With "out of reach": whom the line aims at and with what ("The Quay Watchman, with the Shortsword"). */
  detail: string | null;
  /** What the attack could bring, as the VTT stated it before the roll; null when it stated none (a save spell). */
  stakes: AttackStakes | null;
  /** The action's own name ("Magic Missile"), for the roll line to say; null when the server gave none. */
  actionName: string | null;
  /** The action's kind ("attack", "spell", "unarmed"); null when the server gave none. */
  actionKind: string | null;
}

/** An attack's possible outcomes against its target, the VTT's (combat_options actions[].outcomes, Zephyrex VTT
 * 81fe4fb): the pack's rules and the target's AC, never this product's. */
export interface AttackStakes {
  action: string;
  /** Set for a save spell: its outcomes are the target's saving throw (Zephyrex VTT 341bf55). */
  save_dc: number | null;
  hit_at: string;
  on_hit: string;
  on_miss: string | null;
  on_crit: string | null;
  on_fumble: string | null;
}

const said = (value: unknown): string | null => (typeof value === 'string' && value.trim() !== '' ? value.trim() : null);

function attackStakes(value: unknown): AttackStakes | null {
  const hitAt = said(Reflect.get(Object(value), 'hit_at'));
  const onHit = said(Reflect.get(Object(value), 'on_hit'));
  if (hitAt === null || onHit === null) return null;
  const dc = Reflect.get(Object(value), 'save_dc');
  return {
    action: said(Reflect.get(Object(value), 'action')) ?? 'an attack',
    save_dc: typeof dc === 'number' ? dc : null,
    hit_at: hitAt,
    on_hit: onHit,
    on_miss: said(Reflect.get(Object(value), 'on_miss')),
    on_crit: said(Reflect.get(Object(value), 'on_crit')),
    on_fumble: said(Reflect.get(Object(value), 'on_fumble')),
  };
}

const sentence = (text: string): string => (/[.!?…]$/u.test(text) ? text : `${text}.`);

/**
 * The attack's outcomes, said before its roll line (the operator, 2026-12-13: "I need to see the possible outcomes of
 * every dice roll"): whom, with what, what it takes to hit, then what a hit, a miss, and the pack's natural rolls bring.
 */
export function attackStakesLine(
  actor: string,
  target: string,
  stakes: AttackStakes,
  /** The action's kind (CombatTurn.actionKind): a grapple or shove is used on someone, never cast (scen203). */
  kind: string | null = null,
): string {
  // A save spell's outcomes are the target's saving throw: failed or saved, never a hit or a miss. A grapple or shove
  // ("unarmed", Zephyrex VTT 43b6e05) is a save too, but used, never cast (scen203, 2026-12-14: "Fennick Quill casts
  // Shove (knock prone) at the half-orc's two mates").
  if (stakes.save_dc !== null)
    return [
      kind === 'unarmed' ? `${actor} uses ${stakes.action} on ${target}.` : `${actor} casts ${stakes.action} at ${target}.`,
      `To save: ${sentence(stakes.hit_at)}`,
      `Failed save: ${sentence(stakes.on_hit)}`,
      ...(stakes.on_miss === null ? [] : [`Saved: ${sentence(stakes.on_miss)}`]),
    ].join(' ');
  return [
    `${actor} attacks ${target} with ${stakes.action}.`,
    `To hit: ${sentence(stakes.hit_at)}`,
    `Hit: ${sentence(stakes.on_hit)}`,
    `Miss: ${sentence(stakes.on_miss ?? 'No damage')}`,
    ...(stakes.on_crit === null ? [] : [`Critical: ${sentence(stakes.on_crit)}`]),
    ...(stakes.on_fumble === null ? [] : [`Fumble: ${sentence(stakes.on_fumble)}`]),
  ].join(' ');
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
  const choices = Reflect.get(Object(answer), 'choices');
  const detail = Reflect.get(Object(answer), 'detail');
  return {
    detail: typeof detail === 'string' && detail !== '' ? detail : null,
    choices: Array.isArray(choices) ? choices.filter((one): one is string => typeof one === 'string') : [],
    acted: Reflect.get(Object(answer), 'acted') === true,
    targetIds: Array.isArray(targets) ? targets.filter((one): one is string => typeof one === 'string') : [],
    reason: typeof reason === 'string' ? reason : '',
    result: result !== null && typeof result === 'object' ? (result as Record<string, unknown>) : null,
    stakes: attackStakes(Reflect.get(Object(answer), 'stakes')),
    actionName: said(Reflect.get(Object(answer), 'action_name')),
    actionKind: said(Reflect.get(Object(answer), 'action_kind')),
  };
}

/** The VTT's result as a roll line: who did it, to whom, the roll, the hit and the damage. */
export function combatLine(
  actor: string,
  targets: readonly string[],
  result: Record<string, unknown> | null,
  action: string | null = null,
  kind: string | null = null,
): string {
  if (result === null) return `${actor} holds.`;
  // A spell is named, so the story tells that spell (scen200, 2026-12-14: Magic Missile, unnamed, was told as flame).
  const casts = action !== null && action.trim() !== '' ? `casts ${action.trim()} at` : 'casts at';
  // Moved toward the target first (Zephyrex VTT d0200cf's approach): too far, a Dash and no blow; else the move, then
  // the blow as any other (scen184's jump-the-watchman: a shortsword at a watchman across the room).
  const moved = result.moved;
  if (moved !== null && typeof moved === 'object') {
    const feet = Reflect.get(moved, 'feet');
    const far = typeof feet === 'number' && feet > 0 ? ` ${feet} ft` : '';
    const who = targets.join(', ') || 'the target';
    if (Reflect.get(moved, 'dashed') === true)
      return `${actor} dashes${far} toward ${who}, not yet in reach: no blow is struck.`;
    const rest: Record<string, unknown> = { ...result };
    delete rest.moved;
    return far === ''
      ? combatLine(actor, targets, rest, action, kind)
      : `${actor} closes${far}. ${combatLine(actor, targets, rest, action, kind)}`;
  }
  // A healing spell (the VTT's slots, 12e8acb): what it restored, never a hit or a miss.
  if (typeof result.healed === 'number') {
    const who = targets.join(', ') || 'themselves';
    const now = typeof result.target_hp === 'number' ? `; ${result.target_hp} HP now` : '';
    return `${actor} heals ${who}: ${result.healed} HP restored${now}.`;
  }
  // A grapple or shove (Zephyrex VTT 43b6e05): the target saves against it; a failed save grapples, knocks prone or
  // pushes them, and no damage is done. Never told as a spell cast.
  if (kind === 'unarmed' && typeof result.save_dc === 'number') {
    const who = targets.join(', ') || 'the target';
    const total = typeof result.total === 'number' ? result.total : result.roll;
    const rolled = typeof total === 'number' ? `, rolled ${total}` : '';
    const ability = typeof result.save_ability === 'string' ? result.save_ability : 'strength';
    const save = `${ability.charAt(0).toUpperCase()}${ability.slice(1)} save`;
    const condition = typeof result.condition === 'string' ? result.condition.trim().toLowerCase() : '';
    const then =
      result.saved === true
        ? 'nothing happens'
        : condition !== ''
          ? `${who} now ${condition}`
          : Array.isArray(result.pushed_to)
            ? `${who} pushed back 5 ft`
            : 'nothing happens';
    const used = action !== null && action.trim() !== '' ? action.trim() : 'a grapple';
    return `${actor} uses ${used} on ${who}: ${save} against DC ${result.save_dc}${rolled}: ${result.saved === true ? 'saved' : 'failed'}; ${then}.`;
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
    return `${actor} ${casts} ${who}: ${ability} save against DC ${result.save_dc}${rolled}: ${result.saved === true ? 'saved' : 'failed'}${dealt}${hpLeft}${fell}.`;
  }
  // A spell that strikes without a roll or a save (the VTT's Magic Missile, 2026-12-08: its darts from the spell's own
  // text): what it dealt, never a hit or a miss the dice didn't decide. No d20 was rolled: natural_roll is null and roll 0.
  if (
    result.hit === true &&
    typeof result.slot_level === 'number' &&
    typeof result.save_dc !== 'number' &&
    typeof result.natural_roll !== 'number' &&
    (typeof result.roll !== 'number' || result.roll === 0)
  ) {
    const who = targets.join(', ') || 'the target';
    const dealt = typeof result.damage === 'number' ? `${result.damage} damage` : 'it strikes';
    const hpLeft = typeof result.target_hp === 'number' ? `; ${result.target_hp} HP left` : '';
    const fell = result.target_defeated === true ? '; down' : '';
    return `${actor} ${casts} ${who}: ${dealt}${hpLeft}${fell}.`;
  }
  // A monster's Multiattack (the VTT's strikes[], 2026-12-08): each strike's roll, how many hit, the whole damage.
  const strikes = Array.isArray(result.strikes)
    ? (result.strikes as unknown[]).filter((one): one is Record<string, unknown> => typeof one === 'object' && one !== null)
    : [];
  if (strikes.length > 1) {
    const whom = targets.length > 0 ? ` ${targets.join(', ')}` : '';
    const times = strikes.length === 2 ? 'twice' : strikes.length === 3 ? 'three times' : `${strikes.length} times`;
    const rolls = strikes.map((one) => one.roll).filter((roll): roll is number => typeof roll === 'number');
    const rolled = rolls.length > 0 ? ` (rolled ${rolls.join(', ')})` : '';
    const hits = strikes.filter((one) => one.hit === true).length;
    const landed = hits === 0 ? 'all miss' : `${hits} ${hits === 1 ? 'hit' : 'hits'}`;
    const damage = typeof result.damage === 'number' && hits > 0 ? `, ${result.damage} damage` : '';
    const left = typeof result.target_hp === 'number' && hits > 0 ? `; ${result.target_hp} HP left` : '';
    const down = result.target_defeated === true ? '; down' : '';
    return `${actor} attacks${whom} ${times}${rolled}: ${landed}${damage}${left}${down}.`;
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
export function unresolvedLine(actor: string, outOfReach: string | null = null): string {
  // Out of reach, said so (scen184's jump-the-watchman: a shortsword at a watchman across the room "matched nothing"
  // ten rounds running).
  if (outOfReach !== null)
    return `${actor} can't reach ${outOfReach.replace(', with the ', ' with the ')}: no blow is struck.`;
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
/**
 * Whom the GM's seat runs in a fight: an NPC on a side (hostile or friendly to the party), never a party member and
 * never a bystander. A neutral NPC in the order is run by the AI like the party, so the GM's line waits for the next
 * NPC who is in the fight (run105e's gm-hooks, 2026-12-08: nine bystanders in the river-men brawl each took one GM
 * line, "has the rivermen press the attack" landed on a bystander's turn nine times in ten, and ten lines moved
 * the order one round).
 */
export function gmRuns(combatant: Combatant | undefined, party: ReadonlySet<string>): boolean {
  if (combatant === undefined || combatant.personId === null || party.has(combatant.personId)) return false;
  return combatant.disposition !== 'neutral';
}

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
