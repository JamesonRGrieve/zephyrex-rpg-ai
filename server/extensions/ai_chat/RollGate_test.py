# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every story line reaches the decision model, speech with its own instructions (the operator, 2026-11-25: "a roll
should've been triggered and didn't": Seraphine's "kneels to press a palm to the dusty floorboards, feeling for
cold spots" had no attempt word, so the model was never asked)."""

from __future__ import annotations

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.RollDecision import (  # type: ignore[import-not-found]
    is_attempt,
    is_speech,
    roll_questions,
)

NO_ROLL = CONTRACT["decide_roll"]["none"]
OPTIONS = {
    "characteristics": [{"name": "Wisdom", "slug": "wisdom"}],
    "skills": [{"name": "Perception", "slug": "perception"}, {"name": "Religion", "slug": "religion"}],
    "difficulties": [{"slug": "easy"}, {"slug": "medium"}, {"slug": "hard"}],
}
FEELING = (
    "Seraphine Dusk kneels briefly to press a palm to the dusty floorboards, feeling for cold spots or disturbances."
)


def test_speech_is_told_apart() -> None:
    assert is_speech('Seraphine Dusk (to everyone): "Stay close."')
    assert is_speech('A (to B): "One."\nA (to everyone, shouts): "Two."')
    assert not is_speech(FEELING)
    assert not is_speech('Seraphine Dusk (to everyone): "Stay close."\nSeraphine Dusk draws her mace.')


def test_an_action_without_an_attempt_word_is_still_asked_with_no_roll_offered() -> None:
    assert not is_attempt(FEELING)
    questions, picks = roll_questions(OPTIONS, "narrative", "Seraphine Dusk", is_attempt(FEELING))
    # Whether to roll is its own yes/no question; which test is asked among the tests only.
    assert list(questions["gate"]["criteria"]) == [NO_ROLL, CONTRACT["decide_roll"]["gate_yes"]]
    assert NO_ROLL not in list(questions["roll"]["criteria"]) and "Perception" in list(questions["roll"]["criteria"])
    assert picks[NO_ROLL] == {"kind": "none"}


def test_a_plain_attempt_has_the_model_pick_the_test_outright() -> None:
    climbing = "Garrow Blackthorn tries to climb the ivy to the upper window."
    assert is_attempt(climbing)
    questions, _picks = roll_questions(OPTIONS, "narrative", "Garrow Blackthorn", is_attempt(climbing))
    assert "gate" not in questions and NO_ROLL not in list(questions["roll"]["criteria"])


def test_each_option_says_what_it_covers() -> None:
    # The scenario suite, 2026-11-25: a Rogue's every action was rolled as Sleight of Hand among 25 bare names.
    questions, _picks = roll_questions(OPTIONS, "mechanical", "Fennick Quill", False)
    criteria = questions["roll"]["criteria"]
    assert isinstance(criteria, dict)
    assert NO_ROLL not in criteria
    assert "noticing" in criteria["Perception"] and criteria["Wisdom"]


def test_speech_is_asked_with_no_roll_offered_and_its_own_instructions() -> None:
    # The scenario suite, 2026-11-25: "Let us in" to a gate guard and a lie to a troll were never asked.
    asking = 'Dingus (to Gate Guard): "Trolls on the south road, and this boy needs a bed. Let us in."'
    assert is_speech(asking) and not is_attempt(asking)
    questions, picks = roll_questions(OPTIONS, "mechanical", "Dingus", is_attempt(asking), is_speech(asking))
    assert picks[NO_ROLL] == {"kind": "none"}
    told = str(questions["gate"]["instructions"])
    assert told.startswith("Dingus just spoke.") and "lying to them, persuading someone unwilling, threatening" in told


def test_a_roll_is_made_only_on_a_confident_yes() -> None:
    # The operator, 2026-11-26: "What was the perception roll for?" Fennick asking the barkeep about the hearthstone was
    # rolled as Perception at 0.19, the top of 25 options with No roll among them.
    from zephyrex.extensions.ai_chat.RollDecision import roll_pick

    asking = 'Fennick Quill (to The Barkeep, whispers): "Has anyone ever..."'
    _questions, picks = roll_questions(OPTIONS, "mechanical", "Fennick Quill", False, is_speech(asking))
    yes = CONTRACT["decide_roll"]["gate_yes"]
    unsure = {"gate": {"choice": yes, "probability": 0.4}, "roll": {"choice": "Perception", "probability": 0.19}}
    assert roll_pick(unsure, picks, OPTIONS) == {"kind": "none"}
    assert roll_pick({"gate": {"choice": NO_ROLL, "probability": 0.9}}, picks, OPTIONS) == {"kind": "none"}
    sure = {
        "gate": {"choice": yes, "probability": 0.85},
        "roll": {"choice": "Perception"},
        "difficulty": {"choice": "hard"},
    }
    assert (roll_pick(sure, picks, OPTIONS) or {}).get("name") == "perception"


def test_the_gate_names_what_needs_a_roll_too() -> None:
    # The scenario suite on build79, 2026-11-26: hiding, watching unseen and lying to a troll came out no roll when the
    # gate listed only what needs none.
    questions, _picks = roll_questions(OPTIONS, "narrative", "Dingus", False, False)
    told = str(questions["gate"]["instructions"])
    assert "sneaking or hiding" in told and "watching others unseen" in told and "No roll for walking" in told
