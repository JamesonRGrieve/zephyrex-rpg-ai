# SPDX-License-Identifier: AGPL-3.0-or-later
"""Something picked up that the records don't hold (the operator, 2026-12-03): the decision model judges whether it
would be here, would be here only with luck, or would not be here at all; luck is a second question, how likely, and
the VTT's roll against that chance (rpg_dice.roll_chance). A tankard on a bar's table is simply there; coins left on
it need luck; the Eye of Vecna is not there. Pure: the route (BLL_AI_StoryCheck.py) asks, rolls and gives the item.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]

FINDS: dict[str, Any] = CONTRACT["item_finds"]
TAKE_WORDS = re.compile(rf"\b(?:{CONTRACT['story_checks']['words']['take_words']})\b", re.IGNORECASE)
REACH_WORDS = re.compile(rf"\b(?:{FINDS['reach_words']})\b", re.IGNORECASE)


#: A verb (and its particle) whose object opens with a possessive: the person's own gear or an idiom.
OWN_OBJECT = re.compile(rf"\w+(?: (?:up|out|for|down|back|off))? (?:{FINDS['own_words']})\b", re.IGNORECASE)


def reaches_for(line: str) -> bool:
    """Whether the line has someone take something: the story checks' take words, or a taking they miss (contract
    item_finds.reach_words: "tears the heel off a loaf", "cuts the purse off his belt"). A take whose object opens
    with a possessive ("pulls his dagger", "reaches for her bow", "takes her time") is their own gear or an idiom,
    never a find (item_finds $reach_words_2)."""
    found = [*TAKE_WORDS.finditer(line), *REACH_WORDS.finditer(line)]
    return any(OWN_OBJECT.match(line, one.start()) is None for one in found)


def opening_person(line: str, persons: Mapping[str, Mapping[str, Any]]) -> tuple[str, str] | None:
    """The person a narrated line opens on, as (id, name): the GM seat writes "Fennick Quill snatches a broken stool
    leg…" with no speaker (scen106's gm-hooks, 2026-12-09). The longest name the line starts with, then a space or a
    possessive; None when it opens on no one."""
    text = line.lstrip()
    named = sorted(
        ((str(person_id), str(person.get("name") or "").strip()) for person_id, person in persons.items()),
        key=lambda one: -len(one[1]),
    )
    for person_id, name in named:
        if name and re.match(rf"{re.escape(name)}(?:'s\b|\s)", text):
            return person_id, name
    return None


#: The first question's options, in the contract's order.
_KINDS = ("here", "luck", "absent", "none")


def _fill(text: str, values: Mapping[str, str]) -> str:
    return re.sub(r"\{\{(\w+)\}\}", lambda match: values.get(match.group(1), match.group(0)), text)


def _values(ctx: Mapping[str, Any]) -> dict[str, str]:
    return {
        "name": str(ctx.get("speaker_name") or "They"),
        "place": str(ctx.get("place") or "here"),
        "line": str(ctx.get("line") or "").strip()[:80],
    }


def here_question(ctx: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """What the line takes hold of: an everyday thing, one that needs luck, one that would not be here, or nothing at
    all, each described (the caller's options, never the model's; item_finds $here_question)."""
    return {
        "here": {
            "type": "choice",
            "instructions": _fill(str(FINDS["here_question"]), _values(ctx)),
            "criteria": {str(FINDS[key]): str(FINDS["described"][key]) for key in _KINDS},
        }
    }


def luck_question(ctx: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """How likely it is to be here, among the contract's chances."""
    return {
        "luck": {
            "type": "choice",
            "instructions": _fill(str(FINDS["luck_question"]), _values(ctx)),
            "criteria": list(FINDS["chances"]),
        }
    }


def kind_question(ctx: Mapping[str, Any], kinds: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Which of find_items' kinds the line means, or none of these (find_items ranks a shared word too: "the long
    pew" shares "long" with Longsword; item_finds $kind_question)."""
    # Each kind with the wiki's one-line summary when it has one (wiki b3989c7): "a sling stone" is "Sling bullets"
    # only by what they are, never by their names.
    described: dict[str, str] = {}
    for one in kinds:
        if _shown(one) and _shown(one) not in described:
            described[_shown(one)] = str(one.get("summary") or "").strip()
    return {
        "kind": {
            "type": "choice",
            "instructions": _fill(str(FINDS["kind_question"]), _values(ctx)),
            "criteria": {**described, str(FINDS["kind_none"]): ""},
        }
    }


def kind_of(answer: Any, kinds: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The kind a sure answer names, the first of that name; None for none of these, an unsure or unknown answer."""
    names = [_shown(one) for one in kinds]
    picked = choice(answer, names)
    return next((dict(one) for one in kinds if picked is not None and _shown(one) == picked), None)


def _shown(kind: Mapping[str, Any]) -> str:
    """A kind's name as the decider sees it: without a bundle's count ("Crossbow bolts (20)" is "Crossbow bolts"; one
    bolt taken read as none of these, item_finds $kind_question_2)."""
    return re.sub(r"\s*\([^()]*\)\s*$", "", str(kind.get("name") or "")).strip()


def item_state(ctx: Mapping[str, Any]) -> str:
    """What the decision model reads: where it is, what is known to lie here, the lines before and the line."""
    lying = ctx.get("items_here") or []
    names = [str(one.get("name")) for one in lying if isinstance(one, Mapping) and one.get("name")]
    recent = [str(one) for one in (ctx.get("recent") or [])][-3:]
    line = f"{ctx.get('speaker_name') or 'The GM'}: {str(ctx.get('line') or '').strip()}"
    parts = [f"Where: {ctx.get('place') or 'unknown'}."]
    if names:
        parts.append(_fill(str(FINDS["lying_here"]), {"items": ", ".join(names)}))
    parts.extend(one for one in recent if one != line)
    parts.append(line)
    return "\n".join(parts)


def choice(answer: Any, options: Sequence[str]) -> str | None:
    """The answer's choice, among the options and sure enough (item_finds.certainty); else None."""
    if not isinstance(answer, Mapping) or answer.get("choice") not in options:
        return None
    probability = answer.get("probability")
    sure = float(probability) if isinstance(probability, (int, float)) else 1.0
    return str(answer["choice"]) if sure >= float(FINDS["certainty"]) else None


def verdict(answer: Any) -> str | None:
    """ "here", "luck" or "absent" from the first question's answer; nothing taken hold of decides nothing, as an
    unsure answer does."""
    picked = choice(answer, [str(FINDS[key]) for key in _KINDS])
    return next((key for key in ("here", "luck", "absent") if picked == str(FINDS[key])), None)


def chance_of(answer: Any) -> int | None:
    """The chance, in percent, from the luck question's answer."""
    picked = choice(answer, list(FINDS["chances"]))
    return int(FINDS["chances"][picked]) if picked is not None else None


def luck_label(ctx: Mapping[str, Any]) -> str:
    return _fill(str(FINDS["luck_label"]), _values(ctx))


def absent_note(ctx: Mapping[str, Any]) -> str:
    return _fill(str(FINDS["absent_note"]), _values(ctx))
