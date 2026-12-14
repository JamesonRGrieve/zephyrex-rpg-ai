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


#: A grapple or shove (combat.ts combatLine, Zephyrex VTT 43b6e05): "Brakka Ironmantle uses Grapple on the half-orc
#: dockhand: Strength save against DC 13, rolled 9: failed; the half-orc dockhand is grappled."
_MANEUVER = re.compile(
    r"(?:^|\.\s+)(?P<actor>[^.]+?) uses (?P<action>[^.:]+?) on (?P<target>[^.:]+?): [A-Za-z]+ save against DC \d+"
    r"(?:, rolled -?\d+)?: (?P<result>saved|failed); (?P<then>[^.]+)\."
)

#: A person's turn the VTT resolved nothing for (combat.ts unresolvedLine).
_UNRESOLVED = re.compile(r"(?:^|\.\s+)(?P<actor>[^.]+?)'s attempt matches nothing the VTT can resolve")

#: What a blow left its target, in the roll line ("; 1 HP left").
_HP_LEFT = re.compile(r"; [^.;]*?HP left(?=[.;])")


def a_blow_told(roll: str) -> bool:
    """Whether a roll line is the VTT's attack, hit or miss, or its grapple or shove (combat.ts combatLine)."""
    return _ATTACK.search(roll) is not None or _MANEUVER.search(roll) is not None


def roll_quoted(roll: str) -> str:
    """The roll line as roll_told quotes it: without the hit points a blow left (contract prompt.$roll_quoted)."""
    return _HP_LEFT.sub("", roll)


def roll_outcome(roll: str) -> str:
    """The lead for roll_told ("What happened: ... "), or "" for a line it can't read."""
    said = PROMPT["roll_outcome"]
    told = ""
    attack = _ATTACK.search(roll)
    check = _CHECK.search(roll)
    unresolved = _UNRESOLVED.search(roll)
    maneuver = _MANEUVER.search(roll)
    if maneuver is not None:
        # The target's save decides it; no blow lands either way (contract prompt.roll_outcome.$maneuver).
        told = (
            str(said["maneuver_saved" if maneuver["result"] == "saved" else "maneuver_failed"])
            .replace("{{actor}}", maneuver["actor"].strip())
            .replace("{{action}}", maneuver["action"].strip())
            .replace("{{target}}", maneuver["target"].strip())
            .replace("{{then}}", maneuver["then"].strip())
        )
    elif attack is None and check is None and unresolved is not None:
        # Told in the story's words, never the line's (contract prompt.roll_outcome.$unresolved).
        told = str(said["unresolved"]).replace("{{actor}}", unresolved["actor"].strip())
    elif attack is not None:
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
