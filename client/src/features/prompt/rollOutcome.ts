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

/** The lead for roll_told ("What happened: ... "), or "" for a line it can't read. */
export function rollOutcome(roll: string): string {
  const said = PROMPT.roll_outcome;
  let told = '';
  const attack = ATTACK.exec(roll)?.groups;
  const check = CHECK.exec(roll)?.groups;
  if (attack !== undefined) {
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
