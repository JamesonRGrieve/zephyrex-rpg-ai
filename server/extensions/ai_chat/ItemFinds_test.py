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
    opening_person,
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


def test_a_taking_the_take_words_miss_is_read_and_a_search_or_a_parting_is_not() -> None:
    """scen106 (2026-12-09): these four were never asked whether the thing would be here."""
    assert reaches_for("Fennick tears the heel off a loaf on the next table and eats it.")
    assert reaches_for("Brakka kneels on the downed half-orc and cuts the purse off his belt.")
    assert reaches_for("Corin breaks a loose board off the rotted shelving.")
    assert reaches_for("Odo Brackwater reaches over the bar for the Eye of Vecna.")
    assert not reaches_for("Garrow Venn breaks off from the boatmen and backs toward the stair.")
    assert not reaches_for("She searches the floor ahead for pressure plates and tripwires.")
    assert not reaches_for("She cuts at the lanky bandit as he reaches for his crossbow.")


def test_a_narrated_line_is_taken_by_the_person_it_opens_on() -> None:
    persons = {"f": {"name": "Fennick Quill"}, "q": {"name": "Fennick"}, "m": {"name": "Mags Thornbury"}}
    line = "Fennick Quill snatches a broken stool leg out of the wreckage."
    assert opening_person(line, persons) == ("f", "Fennick Quill")
    assert opening_person("Mags Thornbury's cudgel comes down.", persons) == ("m", "Mags Thornbury")
    assert opening_person("Rain hammers the shutters; Fennick Quill ducks.", persons) is None
    assert opening_person("Magsy waves.", persons) is None


def test_the_questions_offer_only_the_contracts_options() -> None:
    asked = here_question(_ctx())
    assert list(asked["here"]["criteria"]) == [FINDS["here"], FINDS["luck"], FINDS["absent"], FINDS["none"]]
    assert all(asked["here"]["criteria"].values())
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
    # Nothing to take hold of ("takes a deep breath", a search for a tripwire) finds nothing and notes nothing.
    assert verdict({"choice": FINDS["none"], "probability": 0.9}) is None


def test_luck_is_the_contracts_chance_for_the_answer() -> None:
    assert chance_of({"choice": "unlikely", "probability": 0.7}) == FINDS["chances"]["unlikely"]
    assert chance_of({"choice": "certain"}) is None
