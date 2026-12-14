# SPDX-License-Identifier: AGPL-3.0-or-later
"""Whether an action needs a roll, by the decision model, against the case file the lite twin runs too."""

from __future__ import annotations

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.RollDecision import (  # type: ignore[import-not-found]
    advantage_pick,
    advantage_question,
    attempt_stands,
    deeds_stand,
    is_attempt,
    light_outcome,
    roll_pick,
    roll_questions,
    social_at_seat,
)

CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "roll-decision-cases.json").read_text())


@pytest.mark.parametrize("case", CASES["question_cases"], ids=[case["name"] for case in CASES["question_cases"]])
def test_the_roll_questions(case: dict[str, Any]) -> None:
    questions, picks = roll_questions(
        case["options"], case["mode"], case["actor"], case.get("attempt", False), case.get("speech", False)
    )
    assert (questions, picks) == (case["questions"], case["picks"])


@pytest.mark.parametrize("case", CASES["pick_cases"], ids=[case["name"] for case in CASES["pick_cases"]])
def test_what_the_answers_pick(case: dict[str, Any]) -> None:
    options = CASES["options"] if case["pack"] else None
    _questions, picks = roll_questions(options, "narrative", "Kord")
    assert roll_pick(case["answers"], picks, options) == case["pick"]


@pytest.mark.parametrize("case", CASES["outcome_cases"], ids=[str(case["total"]) for case in CASES["outcome_cases"]])
def test_a_light_rolls_outcome(case: dict[str, Any]) -> None:
    assert light_outcome(case["total"]) == case["outcome"]


@pytest.mark.parametrize("case", CASES["attempt_cases"], ids=[case["line"] for case in CASES["attempt_cases"]])
def test_an_attempt(case: dict[str, Any]) -> None:
    assert is_attempt(case["line"]) is case["attempt"]


@pytest.mark.parametrize("case", CASES["pick_cases_5e"], ids=[case["name"] for case in CASES["pick_cases_5e"]])
def test_a_system_test_without_a_sheet(case: dict[str, Any]) -> None:
    _questions, picks = roll_questions(CASES["options_5e"], "narrative", "Fennick")
    assert roll_pick(case["answers"], picks, CASES["options_5e"]) == case["pick"]


@pytest.mark.parametrize(
    "case", CASES["narrative_pick_cases_5e"], ids=[case["name"] for case in CASES["narrative_pick_cases_5e"]]
)
def test_what_rolls_in_narrative_play(case: dict[str, Any]) -> None:
    # Only the narrative roll kinds, at the narrative certainty (the operator, 2026-12-02); the kinds the gate split
    # from them on 2026-12-04 roll too (scen106).
    _questions, picks = roll_questions(CASES["options_5e"], "narrative", "Fennick")
    assert roll_pick(case["answers"], picks, CASES["options_5e"], "narrative") == case["pick"]


# The GM's discretion over a roll (the operator, 2026-11-30: "DM discretion to determine advantage / disadvantages via
# decision model").
def test_the_edge_is_asked_only_where_the_systems_test_has_advantage() -> None:
    asked = advantage_question({"test_kind": "d20-over"}, "Wren", "Stealth (medium)")
    assert asked is not None and set(asked["criteria"]) == {"advantage", "no edge either way", "disadvantage"}
    assert "Wren" in asked["instructions"] and "Stealth (medium)" in asked["instructions"]
    assert advantage_question({"test_kind": "d100-under"}, "Wren", "Awareness") is None
    assert advantage_question(None, "Wren", "Stealth") is None


def test_an_edge_only_on_a_confident_call() -> None:
    assert advantage_pick({"choice": "advantage", "probability": 0.81}) == "advantage"
    assert advantage_pick({"choice": "disadvantage", "probability": 0.7}) == "disadvantage"
    assert advantage_pick({"choice": "advantage", "probability": 0.41}) is None
    assert advantage_pick({"choice": "no edge either way", "probability": 0.95}) is None
    assert advantage_pick(None) is None


def test_someone_elses_words_at_the_players_character_are_never_a_check_on_them() -> None:
    # The operator, 2026-12-13: "Rolls that impede player agency? Do you even know how DnD works?"
    barkeep = 'The Barkeep (to Quentin Ashford): "Put the knife away, love, and sit down."'
    assert social_at_seat("Persuasion (medium)", barkeep, "Quentin Ashford")
    assert social_at_seat("Intimidation", 'The Barkeep: "Quentin, out. Now."', "Quentin Ashford")
    # Words at someone else, or a test that isn't words, are still rolled.
    assert not social_at_seat("Persuasion (medium)", 'Mira (to The Barkeep): "Two ales, please."', "Quentin Ashford")
    assert not social_at_seat("Athletics", "The Barkeep grabs Quentin Ashford's collar.", "Quentin Ashford")
    assert not social_at_seat("Persuasion", barkeep, "")


def test_a_reading_on_deeds_stands_only_as_surely() -> None:
    # scen199's landlady: asking at 0.51, then paying for the table read as slipping something unseen at 0.30, rolled
    # Sleight of Hand. combat-trip: a shove at 0.28 over talking at 0.25 rolled Athletics, rightly.
    def gate(choice: str, probability: float) -> dict[str, Any]:
        return {"gate": {"choice": choice, "probability": probability}}

    assert not deeds_stand(gate("asking or answering", 0.51), gate("slipping something unseen", 0.30))
    assert deeds_stand(gate("talking, joking or planning", 0.25), gate("a hard climb, jump, swim, trip or shove", 0.28))
    assert not deeds_stand(gate("asking or answering", 0.51), None)


def test_an_attempt_word_stands_only_on_a_sure_kind_that_rolls() -> None:
    # scen199: "climbs onto the bar ... pours her best ale over his own head", lying or bluffing at 0.16, rolled
    # Deception. scen190's lockbox, picking a lock at 0.98, still rolls.
    assert not attempt_stands({"gate": {"choice": "lying or bluffing", "probability": 0.16}})
    assert attempt_stands({"gate": {"choice": "picking or forcing a lock", "probability": 0.98}})
    assert not attempt_stands({"gate": {"choice": "talking, joking or planning", "probability": 0.9}})
    assert not attempt_stands(None)
