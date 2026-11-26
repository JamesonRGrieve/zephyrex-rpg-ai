# SPDX-License-Identifier: AGPL-3.0-or-later
"""A spell a line casts, spelled out for the decision model (the operator, 2026-11-26: "Just pull the spell details and
highlight in the question 'x casts y (spell effects) on z'. Listing damage and punitive effects in the question should
be sufficient"): "Seraphine Dusk casts Sacred Flame (The target must succeed on a Dexterity saving throw or take 1d8
Radiant damage.) on the grey shadow." The spells are the campaign system's (the VTT's spells_for_campaign); a spell
counts only after a casting word, and only one that harms (its first paragraph names damage, a save or a condition), so
"slow", "sleep" or "shield" alone in a line are words. Pure; contract combat_turn.spell_cast and its words.

The d1lab, 2026-11-26, on 94 recorded Combat: start calls: with this line before the question, 9/9 fights found and
0/85 false (AUC 1.00); without it, sacred flame on a shade and vicious mockery at a troll were "no fight".
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]

COMBAT: dict[str, Any] = CONTRACT["combat_turn"]


def plain(description: str) -> str:
    """A description's first paragraph as plain words: tags gone, Foundry's @UUID[...]{Name} as Name and
    &Reference[condition ...] as the condition."""
    first = re.split(r"</p>", description or "", maxsplit=1)[0]
    first = re.sub(r"@\w+\[[^\]]*\]\{([^}]*)\}", r"\1", first)
    first = re.sub(r"&Reference\[([^\]\s]+)[^\]]*\]", r"\1", first)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", first))).strip()


def effects(description: str) -> str:
    """A spell's damage and punitive effects: the sentences of its first paragraph that name them ("" when none)."""
    harm = re.compile("|".join(re.escape(word) for word in COMBAT["harm_words"]), re.IGNORECASE)
    sentences = [one.strip() for one in re.split(r"(?<=[.!?])\s+", plain(description)) if one.strip()]
    return " ".join(one for one in sentences if harm.search(one))


def _casting() -> str:
    words = "|".join(re.escape(word) for word in COMBAT["casting_words"])
    fillers = "|".join(re.escape(word) for word in COMBAT["casting_fillers"])
    return rf"\b(?:{words})\b(?:\s+(?:{fillers}))?\s+"


_AIMED = (
    r"\b(?:on|at|upon)\s+((?:the|a|an)\s+[a-z][\w' -]*?|[A-Z][\w'-]*(?:\s+[A-Z][\w'-]*)*)"
    r"(?=[.,;!?]|\s+(?:and|while|as)\b|$)"
)


def spell_line(line: str, spells: Sequence[Mapping[str, Any]]) -> str | None:
    """The cast the line makes, as contract combat_turn.spell_cast ("X casts Y (effects) on Z."), or None when it
    casts no harmful spell of the system's. The caster is the line's opening name; the target, the one the spell is
    aimed at, else the one the line turned on ("turns on the grey shadow and calls sacred flame down on it")."""
    low = line.lower()
    casting = _casting()
    found: list[tuple[int, Mapping[str, Any], str]] = []
    for spell in spells:
        name = str(spell.get("name") or "").strip()
        if not name:
            continue
        hit = re.search(rf"{casting}({re.escape(name.lower())})\b", low)
        what = effects(str(spell.get("description") or "")) if hit else ""
        if hit and what:
            found.append((hit.start(1), spell, what))
    if not found:
        return None
    at, spell, what = min(found, key=lambda one: one[0])
    name = str(spell["name"]).strip()
    caster = re.match(r"\s*((?:[A-Z][\w'-]*\s?)+)", line)
    target = re.search(_AIMED, line[at + len(name) :]) or re.search(_AIMED, line[:at])
    return (
        str(COMBAT["spell_cast"])
        .replace("{{caster}}", caster.group(1).strip() if caster else str(COMBAT["spell_someone"]))
        .replace("{{spell}}", name)
        .replace("{{effects}}", what)
        .replace("{{target}}", target.group(1).strip() if target else str(COMBAT["spell_someone"]))
    )
