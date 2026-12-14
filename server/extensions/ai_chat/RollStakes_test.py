# SPDX-License-Identifier: AGPL-3.0-or-later
"""The stakes a roll is said to have before the dice (the operator's Missing Merchant feedback, 2026-12-11)."""

from __future__ import annotations

from zephyrex.extensions.ai_chat.RollStakes import (  # type: ignore[import-not-found]
    blow_check,
    retry_messages,
    stakes_messages,
    stakes_of,
    stakes_story,
    struck,
)


def test_the_question_names_the_roller_and_the_roll_and_carries_the_story() -> None:
    messages = stakes_messages("Quentin Ashford", "Deception (medium)", ["The barkeep glares.", "", "Quentin grins."])
    assert messages[0]["role"] == "system"
    assert "Quentin Ashford is about to make a Deception (medium) roll" in messages[0]["content"]
    assert messages[1] == {"role": "user", "content": "The barkeep glares.\nQuentin grins."}


def test_an_answer_with_every_outcome_is_the_stakes() -> None:
    answer = (
        'Here: {"goal": "talk the barkeep out of calling the watch", "success": "She lets it go.",'
        ' "failure": "She sends for the watch.", "critical_failure": "She throws him out.",'
        ' "critical_success": "She stands him a drink."}'
    )
    assert stakes_of(answer) == {
        "goal": "talk the barkeep out of calling the watch",
        "success": "She lets it go.",
        "failure": "She sends for the watch.",
        "critical_failure": "She throws him out.",
        "critical_success": "She stands him a drink.",
    }


def test_an_answer_missing_an_outcome_is_none() -> None:
    assert stakes_of('{"goal": "lie", "success": "It works.", "failure": "It doesn\'t."}') is None
    assert stakes_of("no json at all") is None


def test_someone_elses_roll_never_chooses_for_the_players_character() -> None:
    # The operator, 2026-12-13: the Barkeep's Persuasion stated "Quentin calms down and agrees".
    told = stakes_messages("The Barkeep", "Persuasion", ["The barkeep glares."], "Quentin Ashford")[0]["content"]
    assert "Quentin Ashford is the player's own character" in told
    own = stakes_messages("Quentin Ashford", "Deception (medium)", ["Quentin grins."], "Quentin Ashford")[0]["content"]
    assert "player's own character" not in own


def test_earlier_rolls_are_left_out_of_the_stakes_story() -> None:
    # scen199: the bar-top Deception copied the Insight roll's stakes line word for word.
    history = [
        {"channel": "ic", "content": "Fennick watches her hands.", "x_carded": False, "hidden": False},
        {"channel": "roll", "content": "Fennick tries to read her: Insight.", "x_carded": False, "hidden": False},
        {"channel": "ooc", "content": "brb", "x_carded": False, "hidden": False},
        {"channel": "ic", "content": "A hidden line.", "x_carded": False, "hidden": True},
        {"channel": "ic", "content": "Fennick climbs onto the bar.", "x_carded": False, "hidden": False},
    ]
    assert stakes_story(history, ["ic", "roll"]) == ["Fennick watches her hands.", "Fennick climbs onto the bar."]


def test_only_the_failures_are_read_for_a_blow_and_a_sure_one_is_asked_again() -> None:
    # scen200 (2026-12-14): "Failure: the half-orc swings at you", a blow no die rolled (contract roll_stakes.$blow).
    stakes = {
        "goal": "shove the mate down",
        "success": "The mate goes sprawling over a stool.",
        "failure": "The half-orc swings his fist at Fennick Quill.",
        "critical_failure": "The half-orc grabs Fennick Quill by the collar.",
        "critical_success": "Both mates go down in a heap.",
    }
    state, question = blow_check(stakes)
    assert "sprawling" not in state and "swings his fist" in state and "collar" in state
    assert set(question["blow"]["criteria"]) == {"a blow", "no blow"}
    assert struck({"blow": {"choice": "a blow", "probability": 0.9, "scores": {"a blow": 0.9, "no blow": 0.1}}})
    assert not struck({"blow": {"choice": "no blow", "probability": 0.6, "scores": {"a blow": 0.4, "no blow": 0.6}}})
    assert not struck(None)
    asked = stakes_messages("Fennick Quill", "Persuasion", ["The half-orc roars."])
    again = retry_messages(asked, '{"failure": "he swings"}', "Fennick Quill")
    assert again[:2] == asked and again[2] == {"role": "assistant", "content": '{"failure": "he swings"}'}
    assert again[3]["role"] == "user" and "Fennick Quill" in again[3]["content"]
