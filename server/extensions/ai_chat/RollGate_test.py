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
    # Which kind of thing the turn is is its own question (the rule's kinds and the everyday ones); which test is asked
    # among the tests only.
    assert dict(questions["gate"]["criteria"]) == CONTRACT["decide_roll"]["gate_kinds"]
    assert NO_ROLL not in list(questions["roll"]["criteria"]) and "Perception" in list(questions["roll"]["criteria"])
    assert picks[NO_ROLL] == {"kind": "none"}


def test_a_plain_attempt_has_the_model_pick_the_test_outright() -> None:
    climbing = "Garrow Blackthorn tries to climb the ivy to the upper window."
    assert is_attempt(climbing)
    questions, _picks = roll_questions(OPTIONS, "mechanical", "Garrow Blackthorn", is_attempt(climbing))
    assert "gate" not in questions and NO_ROLL not in list(questions["roll"]["criteria"])


def test_narrative_play_rolls_far_less() -> None:
    # The operator, 2026-12-02: "Skill check frequency should also be a lot lower in narrative mode".
    from zephyrex.extensions.ai_chat.RollDecision import roll_pick

    climbing = "Garrow Blackthorn tries to climb the ivy to the upper window."
    questions, picks = roll_questions(OPTIONS, "narrative", "Garrow Blackthorn", is_attempt(climbing))
    assert "gate" in questions and picks[NO_ROLL] == {"kind": "none"}
    stakes = set(CONTRACT["decide_roll"]["narrative_roll_kinds"])
    ordinary = set(CONTRACT["decide_roll"]["gate_ordinary"])
    for mode in ("narrative", "hybrid"):
        for kind in CONTRACT["decide_roll"]["gate_kinds"]:
            sure = {"gate": {"choice": kind, "probability": 0.9}, "roll": {"choice": "Perception"}}
            rolled = (roll_pick(sure, picks, OPTIONS, mode) or {}).get("kind") == "test"
            assert rolled == (kind in stakes and kind not in ordinary), (mode, kind)
        lock = next(iter(stakes))
        unsure = {"gate": {"choice": lock, "probability": 0.3}, "roll": {"choice": "Perception"}}
        assert roll_pick(unsure, picks, OPTIONS, mode) == {"kind": "none"}
    # Rules as written keeps every kind and the low gate.
    searching = {
        "gate": {"choice": "searching for something hidden", "probability": 0.3},
        "roll": {"choice": "Perception"},
    }
    assert (roll_pick(searching, picks, OPTIONS, "mechanical") or {}).get("kind") == "test"


def test_each_option_says_what_it_covers() -> None:
    # The scenario suite, 2026-11-25: a Rogue's every action was rolled as Sleight of Hand among 25 bare names.
    questions, _picks = roll_questions(OPTIONS, "mechanical", "Fennick Quill", False)
    criteria = questions["roll"]["criteria"]
    assert isinstance(criteria, dict)
    assert NO_ROLL not in criteria
    assert "noticing" in criteria["Perception"] and criteria["Wisdom"]


def test_speech_is_asked_with_no_roll_offered_among_the_same_kinds() -> None:
    # The scenario suite, 2026-11-25: "Let us in" to a gate guard and a lie to a troll were never asked. A turn mixes
    # action and words, so one list holds both (the d1lab, 2026-11-26: asked as an action alone, calming the half-orc
    # scored 0.47; in one list, 0.78).
    asking = 'Dingus (to Gate Guard): "Trolls on the south road, and this boy needs a bed. Let us in."'
    assert is_speech(asking) and not is_attempt(asking)
    questions, picks = roll_questions(OPTIONS, "mechanical", "Dingus", is_attempt(asking), is_speech(asking))
    assert picks[NO_ROLL] == {"kind": "none"}
    kinds = questions["gate"]["criteria"]
    assert "talking past a guard or gatekeeper" in kinds and "sneaking or hiding" in kinds
    assert str(questions["gate"]["instructions"]).startswith("Which of these is what Dingus does or says")


def test_a_roll_is_made_only_on_a_confident_yes() -> None:
    # The operator, 2026-11-26: "What was the perception roll for?" Fennick asking the barkeep about the hearthstone was
    # rolled as Perception at 0.19, the top of 25 options with No roll among them.
    from zephyrex.extensions.ai_chat.RollDecision import roll_pick

    asking = 'Fennick Quill (to The Barkeep, whispers): "Has anyone ever..."'
    _questions, picks = roll_questions(OPTIONS, "mechanical", "Fennick Quill", False, is_speech(asking))
    yes = "searching for something hidden"
    asked = {"gate": {"choice": "asking or answering", "probability": 0.7}, "roll": {"choice": "Perception"}}
    assert roll_pick(asked, picks, OPTIONS) == {"kind": "none"}
    unsure = {"gate": {"choice": yes, "probability": 0.1}, "roll": {"choice": "Perception", "probability": 0.19}}
    assert roll_pick(unsure, picks, OPTIONS) == {"kind": "none"}
    sure = {
        "gate": {"choice": yes, "probability": 0.85},
        "roll": {"choice": "Perception"},
        "difficulty": {"choice": "hard"},
    }
    assert (roll_pick(sure, picks, OPTIONS) or {}).get("name") == "perception"


def test_every_kind_is_a_rule_or_an_everyday_one_and_only_the_rules_roll() -> None:
    # The d1lab, 2026-11-26 (27 recorded turns): the kinds as options, the turn alone, the chosen kind read: AUC 0.92,
    # 11 of 12 rolls found, 2 false; the old yes/no gate 0.49.
    from zephyrex.extensions.ai_chat.RollDecision import roll_pick

    kinds = CONTRACT["decide_roll"]["gate_kinds"]
    ordinary = set(CONTRACT["decide_roll"]["gate_ordinary"])
    assert ordinary < set(kinds) and len(set(kinds) - ordinary) >= 10
    _questions, picks = roll_questions(OPTIONS, "narrative", "Fennick Quill", False, False)
    for kind in kinds:
        answers = {"gate": {"choice": kind, "probability": 0.9}, "roll": {"choice": "Perception"}}
        rolled = (roll_pick(answers, picks, OPTIONS) or {}).get("kind") == "test"
        assert rolled == (kind not in ordinary), kind


def test_the_test_is_asked_among_those_the_kind_is_made_with() -> None:
    # scen187, 2026-12-12: a strongroom lock the gate read at 0.98 rolled Stealth among every test.
    from zephyrex.extensions.ai_chat.RollDecision import kind_tests

    options = {
        "characteristics": [{"name": "Dexterity", "slug": "dex"}, {"name": "Wisdom", "slug": "wis"}],
        "skills": [{"name": "Stealth", "slug": "stealth"}, {"name": "Investigation", "slug": "investigation"}],
        "difficulties": [{"slug": "medium"}],
    }
    questions, _picks = roll_questions(options, "mechanical", "Fennick Quill")
    lock = kind_tests(questions["roll"], "picking or forcing a lock")
    # A lock is worked or forced, never searched (scen201: the lockbox's lock rolled Investigation on its reading).
    assert list(lock["criteria"]) == ["Dexterity"]
    assert lock["instructions"] == questions["roll"]["instructions"]
    # A skill over its bare ability (scen190, 2026-12-12: the lockbox's needle check rolled Wisdom, not Investigation).
    assert list(kind_tests(questions["roll"], "searching for something hidden")["criteria"]) == ["Investigation"]
    # A kind the system has none of the tests for is asked over all of them, as before.
    assert list(kind_tests(questions["roll"], "performing for a crowd")["criteria"]) == list(
        questions["roll"]["criteria"]
    )
    assert list(kind_tests(questions["roll"], "no such kind")["criteria"]) == list(questions["roll"]["criteria"])
