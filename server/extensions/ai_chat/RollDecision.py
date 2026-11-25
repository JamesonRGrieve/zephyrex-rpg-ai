# SPDX-License-Identifier: AGPL-3.0-or-later
"""Whether a character's action needs a roll, and which (the operator, 2026-11-21; DESIGN's needs_roll):
a choice among the campaign's system pack's options (the VTT's test_options for the acting character)
sheet or no sheet; with no system, no roll at all.

The twin of client/src/features/chat/rollDecision.ts, held to contract/roll-decision-cases.json.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]

DECIDE_ROLL: dict[str, Any] = CONTRACT["decide_roll"]


def is_speech(line: str) -> bool:
    """Whether a line is only speech (``Name (to X): "…"`` on every line): words alone are never rolled."""
    lines = [one.strip() for one in line.split("\n") if one.strip()]
    return bool(lines) and all(re.match(r"[^\"“(]*\([^)]*\)\s*:", one) for one in lines)


def is_attempt(line: str) -> bool:
    """Whether a line plainly attempts something uncertain: a do line, not speech, with an attempt word in it. It
    decides only whether "no roll" is offered (the model picks the test outright), never whether the model is asked
    (the operator, 2026-11-25: "a roll should've been triggered and didn't": "kneels to press a palm to the dusty
    floorboards, feeling for cold spots" had no attempt word, so no decision model was ever asked)."""
    if is_speech(line):
        return False
    words = re.split(r"[^\w']+|[\d_]+", line.lower())
    return any(word in words for word in DECIDE_ROLL["attempt_words"])


def roll_questions(
    options: Mapping[str, Any] | None, mode: str, actor: str, attempt: bool = False, speech: bool = False
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, str]]]:
    """The decision model's questions (the roll, and a difficulty under a pack), and what each option picks.
    An attempt (is_attempt) offers no "no roll": the model picks the test. Speech (is_speech) has its own
    instructions: ordinary talk is no roll, words that try to move someone are a check."""
    kind = "mechanical" if mode == "mechanical" else "narrative"
    usual = DECIDE_ROLL["speech"][kind] if speech else DECIDE_ROLL["instructions"][kind]
    template = DECIDE_ROLL["attempt"] if attempt else usual
    instructions = str(template).replace("{{actor}}", actor)
    # Mechanics are never a model's: only the campaign's system's own tests, sheet or no sheet; with no
    # system, no roll and no question.
    if options is None:
        return {}, {}
    picks: dict[str, dict[str, str]] = {} if attempt else {DECIDE_ROLL["none"]: {"kind": "none"}}
    for option in [*options["characteristics"], *options["skills"]]:
        if option["name"] not in picks:
            picks[option["name"]] = {"kind": "test", "name": option["slug"], "label": option["name"]}
    # Each option with what it covers, when the system's options have descriptions (contract decide_roll.$descriptions).
    known = dict(DECIDE_ROLL["descriptions"])
    told = {
        **{
            str(option["name"]): str(option.get("description") or "")
            for option in [*options["characteristics"], *options["skills"]]
        },
    }
    described = {name: told.get(name) or str(known.get(name) or "") for name in picks}
    criteria: Any = (
        described if any(text for name, text in described.items() if name != DECIDE_ROLL["none"]) else list(picks)
    )
    questions = {
        "roll": {"type": "choice", "instructions": instructions, "criteria": criteria},
        "difficulty": {
            "type": "choice",
            "instructions": DECIDE_ROLL["difficulty"],
            "criteria": [difficulty["slug"] for difficulty in options["difficulties"]],
        },
    }
    return questions, picks


def roll_pick(
    answers: Mapping[str, Any] | None, picks: Mapping[str, Mapping[str, str]], options: Mapping[str, Any] | None
) -> dict[str, str] | None:
    """What the answers pick, or None when the roll question named no option."""
    answer = (answers or {}).get("roll")
    if not isinstance(answer, Mapping) or "choice" not in answer:
        return None
    option = picks.get(str(answer["choice"]))
    if option is None:
        return None
    if option["kind"] == "none":
        return {"kind": "none"}
    asked = (answers or {}).get("difficulty")
    slugs = [difficulty["slug"] for difficulty in (options or {}).get("difficulties", [])]
    if isinstance(asked, Mapping) and asked.get("choice") in slugs:
        difficulty = str(asked["choice"])
    else:
        difficulty = str((options or {}).get("default_difficulty") or "")
    label = f"{option['label']} ({difficulty})"
    return {"kind": "test", "name": option["name"], "difficulty": difficulty, "label": label, "source": "system"}


def light_outcome(total: int) -> str:
    """The light dice style's outcome for a total."""
    return next((str(band["outcome"]) for band in DECIDE_ROLL["light"]["bands"] if total >= band["at_least"]), "")
