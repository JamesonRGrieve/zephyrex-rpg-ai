# SPDX-License-Identifier: AGPL-3.0-or-later
"""Who speaks next, by the decision model, against the case file the lite twin runs too."""

from __future__ import annotations

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.TurnDecision import (  # type: ignore[import-not-found]
    pause_question,
    present_cast,
    turn_pick,
    turn_question,
    turn_seat,
    turn_state,
)

CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "turn-decision-cases.json").read_text())


@pytest.mark.parametrize("case", CASES["seat_cases"], ids=[case["name"] for case in CASES["seat_cases"]])
def test_the_persons_seat(case: dict[str, Any]) -> None:
    assert turn_seat(case["chat_seat"], case["playing"]) == case["seat"]


@pytest.mark.parametrize("case", CASES["question_cases"], ids=[case["name"] for case in CASES["question_cases"]])
def test_the_decision_models_question(case: dict[str, Any]) -> None:
    question, picks = turn_question(
        case["cast"],
        case["muted"],
        case["seated"],
        case["seat"],
        case["player"],
        case.get("reachable"),
        case.get("after_person", False),
        case.get("on_vox", False),
    )
    assert (question, picks) == (case["question"], case["picks"])


@pytest.mark.parametrize("case", CASES["pick_cases"], ids=[case["name"] for case in CASES["pick_cases"]])
def test_what_the_answer_picks(case: dict[str, Any]) -> None:
    assert turn_pick(case["answer"], CASES["pick_picks"]) == case["pick"]


def test_the_recent_story() -> None:
    assert turn_state(CASES["state_case"]["lines"]) == CASES["state_case"]["state"]
    for name in ("scene_state_case", "empty_scene_state_case"):
        assert turn_state(CASES[name]["lines"], CASES[name]["scene"]) == CASES[name]["state"]
    # A line is labelled once: the narrator's own label off, a line naming its speaker unlabelled (chat 68b3c588).
    assert turn_state(CASES["labelled_once_case"]["lines"]) == CASES["labelled_once_case"]["state"]
    # The person's own latest line shows past the window (scen199).
    assert turn_state(CASES["own_line_case"]["lines"]) == CASES["own_line_case"]["state"]


@pytest.mark.parametrize("case", CASES["presence_cases"], ids=[case["name"] for case in CASES["presence_cases"]])
def test_who_is_in_the_scene(case: dict[str, Any]) -> None:
    assert present_cast(case["cast"], case["presence"]) == {"present": case["present"], "vox": case["vox"]}


def test_the_first_round_asks_only_the_players_turn_or_the_story_going_on() -> None:
    # The operator, 2026-12-13: "Two rounds. Just players turn or continue storytelling."
    case = CASES["pause_round_case"]
    assert pause_question(case["picks"], case["seat"], case["player"]) == (case["question"], case["options"])
    no_pause = {name: pick for name, pick in case["picks"].items() if pick["kind"] != "pause"}
    assert pause_question(no_pause, case["seat"], case["player"]) is None
