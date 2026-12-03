# SPDX-License-Identifier: AGPL-3.0-or-later
"""Things picked up that the records don't hold (the operator, 2026-12-03): here, only with luck, or not here."""

from __future__ import annotations

from typing import Any

from zephyrex.extensions.ai_chat.ItemFinds import (  # type: ignore[import-not-found]
    FINDS,
    chance_of,
    here_question,
    item_state,
    luck_question,
    reaches_for,
    verdict,
)


def _ctx(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "line": "Fennick grabs a tankard off the next table.",
        "speaker_name": "Fennick Quill",
        "place": "The Leaning Lantern",
        "items_here": [{"id": "i1", "name": "Mags's Cudgel"}],
        "recent": ["The GM: The brawl dies down."],
    }
    return {**base, **over}


def test_a_line_that_takes_something_is_read_and_one_that_does_not_is_not() -> None:
    assert reaches_for("Fennick grabs a tankard off the next table.")
    assert reaches_for("She pockets the coins on the bar.")
    assert not reaches_for("Fennick sits down by the fire.")


def test_the_questions_offer_only_the_contracts_options() -> None:
    asked = here_question(_ctx())
    assert asked["here"]["criteria"] == [FINDS["here"], FINDS["luck"], FINDS["absent"]]
    assert "Fennick Quill" in asked["here"]["instructions"] and "The Leaning Lantern" in asked["here"]["instructions"]
    assert luck_question(_ctx())["luck"]["criteria"] == list(FINDS["chances"])


def test_the_state_names_the_place_what_lies_here_and_the_line() -> None:
    state = item_state(_ctx())
    assert "The Leaning Lantern" in state
    assert "Mags's Cudgel" in state
    assert state.endswith("Fennick Quill: Fennick grabs a tankard off the next table.")


def test_a_tankard_is_here_coins_need_luck_and_the_eye_of_vecna_is_not() -> None:
    assert verdict({"choice": FINDS["here"], "probability": 0.9}) == "here"
    assert verdict({"choice": FINDS["luck"], "probability": 0.8}) == "luck"
    assert verdict({"choice": FINDS["absent"], "probability": 0.95}) == "absent"


def test_an_unsure_or_unknown_answer_decides_nothing() -> None:
    assert verdict({"choice": FINDS["here"], "probability": 0.2}) is None
    assert verdict({"choice": "a dragon hoard"}) is None
    assert verdict(None) is None


def test_luck_is_the_contracts_chance_for_the_answer() -> None:
    assert chance_of({"choice": "unlikely", "probability": 0.7}) == FINDS["chances"]["unlikely"]
    assert chance_of({"choice": "certain"}) is None
