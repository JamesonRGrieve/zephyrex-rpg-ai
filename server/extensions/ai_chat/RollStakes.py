# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a roll is for and what each way it falls brings, said before the dice (the operator's Missing Merchant feedback,
2026-12-11: "We have no idea what they're rolling for. What's the goal?" and "The outcomes must be stated before the
roll, then acted on. Failure and success thresholds including crit fail and nat 20."). The goal and the outcomes are the
summary model's, from the story; the threshold and the natural rolls are the VTT's (contract roll_stakes)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]

ROLL_STAKES = CONTRACT["roll_stakes"]


def stakes_story(history: Sequence[Mapping[str, Any]], channels: Sequence[str]) -> list[str]:
    """The story the stakes are read from: its shown story lines, earlier rolls' lines left out, since their stakes were
    copied (scen199: the bar-top Deception was given the Insight roll's stakes word for word; one-shots stakes199a, 3/6
    copied with them, 0/6 without)."""
    story = set(channels) - {"roll"}
    return [
        str(turn["content"])
        for turn in history
        if turn["channel"] in story and not turn.get("x_carded") and not turn.get("hidden")
    ]


def stakes_messages(name: str, label: str, story: Sequence[str], seat: str = "") -> list[dict[str, str]]:
    """The summary model's question: the prompt for ``name``'s ``label`` roll, and the story's latest lines. Someone
    else's roll is told the player's character (``seat``) is never chosen for (contract roll_stakes.seat_rule)."""
    prompt = str(ROLL_STAKES["prompt"]).replace("{{name}}", name).replace("{{label}}", label)
    if seat and seat != name:
        prompt += str(ROLL_STAKES["seat_rule"]).replace("{{seat}}", seat)
    window = [line for line in story if line.strip()][-int(ROLL_STAKES["window_lines"]) :]
    return [{"role": "system", "content": prompt}, {"role": "user", "content": "\n".join(window)}]


def stakes_of(text: str) -> dict[str, str] | None:
    """The model's answer as the goal and the four outcomes, each a sentence; None unless every one is there (a roll
    whose stakes are half said is told as before, its outcome then the narrator's)."""
    start, end = text.find("{"), text.rfind("}")
    try:
        parsed = json.loads(text[start : end + 1]) if start != -1 and end > start else None
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    stakes = {str(key): " ".join(str(parsed.get(key) or "").split()) for key in ROLL_STAKES["keys"]}
    return stakes if all(stakes.values()) else None


def blow_check(stakes: Mapping[str, str]) -> tuple[str, dict[str, dict[str, Any]]]:
    """The decision model's state and question: whether a failure strikes someone (contract roll_stakes.$blow). Only
    the failures are read: a test's own success may be a shove or a trip it rolled for."""
    state = "\n".join(f"{key}: {stakes.get(key, '')}" for key in ("failure", "critical_failure"))
    question = {
        "type": "choice",
        "instructions": str(ROLL_STAKES["blow_question"]),
        "criteria": dict(ROLL_STAKES["blow_criteria"]),
    }
    return state, {"blow": question}


def struck(answers: Mapping[str, Any] | None) -> bool:
    """Whether the decision model is sure a failure strikes someone (contract roll_stakes.blow_certainty)."""
    answer = (answers or {}).get("blow")
    if not isinstance(answer, Mapping):
        return False
    scores = answer.get("scores")
    if isinstance(scores, Mapping) and "a blow" in scores:
        chance = scores["a blow"]
    else:
        chance = answer.get("probability") if answer.get("choice") == "a blow" else 0.0
    return float(chance or 0.0) >= float(ROLL_STAKES["blow_certainty"])


def retry_messages(asked: Sequence[Mapping[str, str]], said: str, name: str) -> list[dict[str, str]]:
    """The same question with the answer told back: its blow named, written again (contract roll_stakes.retry_note)."""
    return [
        *[dict(one) for one in asked],
        {"role": "assistant", "content": said},
        {"role": "user", "content": str(ROLL_STAKES["retry_note"]).replace("{{name}}", name)},
    ]
