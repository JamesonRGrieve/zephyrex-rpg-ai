// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * What a roll line did, said plainly for the narrator before the roll line itself (contract prompt.$roll_outcome): an
 * attack's hit or miss with its damage, a check's result with the die it showed, so a total is never read as a natural
 * roll. The twin of server/extensions/ai_chat/RollOutcome.py, held to contract/roll-outcome-cases.json.
 */
import { PROMPT } from '~/contract';

/** An attack line (combat.ts combatLine): "Brakka Ironmantle attacks the half-orc dockhand (rolled 3): miss." */
const ATTACK =
  /(?:^|\.\s+)(?<actor>[^.]+?) attacks (?<target>[^.(]+?)(?: \(rolled -?\d+\))?: (?<result>hit|miss)(?:, (?<damage>\d+) damage)?(?:; [^.;]*?HP left)?(?<down>; down)?\./u;
/** A check line (rollStep.ts testLine): "Fennick Quill: Deception (medium). Rolled 1 (2 on the die) against 15: fails." */
const CHECK =
  /(?:^|\.\s+)(?<who>[^.:]+?): (?<label>[^.(]+?)(?: \([a-z -]+\))?(?:, with (?:advantage|disadvantage))?\. Rolled -?\d+(?: \((?<die>\d+) on the die\))? against \d+: (?<result>succeeds|fails)/u;

/**
 * A grapple or shove (combat.ts combatLine, Zephyrex VTT 43b6e05): "Brakka Ironmantle uses Grapple on the half-orc
 * dockhand: Strength save against DC 13, rolled 9: failed; the half-orc dockhand is grappled."
 */
const MANEUVER =
  /(?:^|\.\s+)(?<actor>[^.]+?) uses (?<action>[^.:]+?) on (?<target>[^.:]+?): [A-Za-z]+ save against DC \d+(?:, rolled -?\d+)?: (?<result>saved|failed); (?<then>[^.]+)\./u;

/** A person's turn the VTT resolved nothing for (combat.ts unresolvedLine). */
const UNRESOLVED = /(?:^|\.\s+)(?<actor>[^.]+?)'s attempt matches nothing the VTT can resolve/u;

/** What a blow left its target, in the roll line ("; 1 HP left"). */
const HP_LEFT = /; [^.;]*?HP left(?=[.;])/gu;

/** The roll line as roll_told quotes it: without the hit points a blow left (contract prompt.$roll_quoted). */
export function rollQuoted(roll: string): string {
  return roll.replace(HP_LEFT, '');
}

/** The lead for roll_told ("What happened: ... "), or "" for a line it can't read. */
export function rollOutcome(roll: string): string {
  const said = PROMPT.roll_outcome;
  let told = '';
  const attack = ATTACK.exec(roll)?.groups;
  const check = CHECK.exec(roll)?.groups;
  const unresolved = UNRESOLVED.exec(roll)?.groups;
  const maneuver = MANEUVER.exec(roll)?.groups;
  if (maneuver !== undefined)
    // The target's save decides it; no blow lands either way (contract prompt.roll_outcome.$maneuver).
    told = (maneuver.result === 'saved' ? said.maneuver_saved : said.maneuver_failed)
      .replaceAll('{{actor}}', (maneuver.actor ?? '').trim())
      .replaceAll('{{action}}', (maneuver.action ?? '').trim())
      .replaceAll('{{target}}', (maneuver.target ?? '').trim())
      .replaceAll('{{then}}', (maneuver.then ?? '').trim());
  else if (attack === undefined && check === undefined && unresolved !== undefined)
    // Told in the story's words, never the line's (contract prompt.roll_outcome.$unresolved).
    told = said.unresolved.replaceAll('{{actor}}', (unresolved.actor ?? '').trim());
  else if (attack !== undefined) {
    const actor = (attack.actor ?? '').trim();
    const target = (attack.target ?? '').trim();
    if (attack.result === 'miss') told = said.attack_miss;
    else {
      // How it ends: down, or still on their feet (contract prompt.roll_outcome.$standing).
      told = (attack.damage ? said.attack_hit : said.attack_hit_bare)
        .replaceAll('{{damage}}', attack.damage ?? '')
        .replaceAll('{{then}}', attack.down ? said.down : said.standing);
    }
    told = told.replaceAll('{{actor}}', actor).replaceAll('{{target}}', target);
  } else if (check !== undefined) {
    const die = check.die;
    const shown =
      die === undefined
        ? said.no_die
        : die === '1'
          ? said.natural_1
          : die === '20'
            ? said.natural_20
            : said.die.replaceAll('{{die}}', die);
    told = said.check
      .replaceAll('{{who}}', (check.who ?? '').trim())
      .replaceAll('{{label}}', (check.label ?? '').trim())
      .replaceAll('{{result}}', check.result ?? '')
      .replaceAll('{{die}}', shown);
  }
  return told === '' ? '' : said.lead.replaceAll('{{told}}', told);
}
