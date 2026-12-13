# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a roll line did, said plainly for the narrator before the roll line itself (contract prompt.$roll_outcome):
an attack's hit or miss with its damage, a check's result with the die it showed, so a total is never read as a
natural roll. The twin of client/src/features/prompt/rollOutcome.ts, held to contract/roll-outcome-cases.json."""

from __future__ import annotations

import re

from zephyrex.extensions.ai_character.Contract import PROMPT  # type: ignore[import-not-found]

#: An attack line (combat.ts combatLine): "Brakka Ironmantle attacks the half-orc dockhand (rolled 3): miss."
_ATTACK = re.compile(
    r"(?:^|\.\s+)(?P<actor>[^.]+?) attacks (?P<target>[^.(]+?)(?: \(rolled -?\d+\))?: (?P<result>hit|miss)"
    r"(?:, (?P<damage>\d+) damage)?(?:; [^.;]*?HP left)?(?P<down>; down)?\."
)
#: A check line (rollStep.ts testLine): "Fennick Quill: Deception (medium). Rolled 1 (2 on the die) against 15: fails."
_CHECK = re.compile(
    r"(?:^|\.\s+)(?P<who>[^.:]+?): (?P<label>[^.(]+?)(?: \([a-z -]+\))?(?:, with (?:advantage|disadvantage))?\. "
    r"Rolled -?\d+(?: \((?P<die>\d+) on the die\))? against \d+: (?P<result>succeeds|fails)"
)


def roll_outcome(roll: str) -> str:
    """The lead for roll_told ("What happened: ... "), or "" for a line it can't read."""
    said = PROMPT["roll_outcome"]
    told = ""
    attack = _ATTACK.search(roll)
    check = _CHECK.search(roll)
    if attack is not None:
        actor, target = attack["actor"].strip(), attack["target"].strip()
        if attack["result"] == "miss":
            told = str(said["attack_miss"])
        else:
            # How it ends: down, or still on their feet (contract prompt.roll_outcome.$standing).
            told = (
                str(said["attack_hit" if attack["damage"] else "attack_hit_bare"])
                .replace("{{damage}}", attack["damage"] or "")
                .replace("{{then}}", str(said["down" if attack["down"] else "standing"]))
            )
        told = told.replace("{{actor}}", actor).replace("{{target}}", target)
    elif check is not None:
        die = check["die"]
        shown = (
            str(said["no_die"])
            if die is None
            else str(said["natural_1"])
            if die == "1"
            else str(said["natural_20"])
            if die == "20"
            else str(said["die"]).replace("{{die}}", die)
        )
        told = (
            str(said["check"])
            .replace("{{who}}", check["who"].strip())
            .replace("{{label}}", check["label"].strip())
            .replace("{{result}}", check["result"])
            .replace("{{die}}", shown)
        )
    return str(said["lead"]).replace("{{told}}", told) if told else ""
