# SPDX-License-Identifier: AGPL-3.0-or-later
"""Large actions need a confident decision (the operator, 2026-11-25: "Perhaps large actions like npc creation should
require a higher certainty?", of the wooden bar authored as an NPC at 0.504 against none)."""

from __future__ import annotations

from typing import Any

from zephyrex.extensions.ai_chat.BLL_AI_Chat import certain  # type: ignore[import-not-found]


def test_a_coin_flip_authors_no_one_and_starts_no_fight() -> None:
    assert not certain({"choice": "the bar", "probability": 0.504}, "npc_needed")
    # Combat: start sits at 0.5 (the d1lab, 2026-11-26: real fights scored 0.58-0.97 with the spell spelled out, other
    # lines at most 0.26): below it, no fight.
    assert not certain({"choice": "a fight starts", "probability": 0.45}, "Combat: start")


def test_a_confident_decision_acts() -> None:
    assert certain({"choice": "the barkeep", "probability": 0.86}, "npc_needed")
    assert certain({"choice": "a fight starts", "probability": 0.93}, "Combat: start")


def test_a_purpose_with_no_level_or_an_answer_with_no_probability_stands() -> None:
    assert certain({"choice": "Perception", "probability": 0.3}, "needs_roll")
    assert certain({"choice": "a fight starts"}, "Combat: start")


def test_a_fight_ends_only_on_a_confident_answer() -> None:
    # The scenario suite, 2026-11-25 (The Split Antler): a fight left running all the way to the town gate. Ending one
    # is as large as starting one.
    # The d1lab, 2026-11-26: a calm kind was never chosen on a fighting line, and was chosen at 0.21-0.88 after one.
    # Self Hosted AI on run105b's 45 labelled calls, 2026-12-07: at 0.2 most still-on lines read calm (29 of 42); 0.7
    # with three distinct calm lines in a row ended no fight early.
    assert not certain({"choice": "talking or bargaining calmly", "probability": 0.21}, "Combat: over")
    assert not certain({"choice": "talking or bargaining calmly", "probability": 0.69}, "Combat: over")
    assert certain({"choice": "talking or bargaining calmly", "probability": 0.71}, "Combat: over")


def test_a_family_asks_the_model_its_setting_names_and_is_read_at_that_models_level(monkeypatch: Any) -> None:
    # The operator, 2026-12-04: families switch to strands-e2b one at a time behind a setting (the decide endpoint's
    # traits.purpose_models), and back by flipping the entry; each model has its own cut.
    from types import SimpleNamespace

    from zephyrex.extensions.ai_chat.BLL_AI_Chat import certain, certainty_level, decide_model

    row = SimpleNamespace(model="d1-2b", traits={"purpose_models": {"Combat: start": "strands-e2b"}})
    assert decide_model(row, "Combat: start") == "strands-e2b"
    assert decide_model(row, "needs_roll") == "d1-2b"
    assert decide_model(SimpleNamespace(model="d1-2b", traits=None), "Combat: start") == "d1-2b"
    # Combat: start: 0.55 for d1-2b and the default, 0.5 for strands-e2b (Self Hosted AI's scen106 score, 2026-12-09).
    assert certainty_level("Combat: start", "strands-e2b") == 0.5
    assert certainty_level("Combat: start", "d1-2b") == 0.55
    assert certainty_level("Combat: start", "another") == 0.55
    # A per-model level is read for the model that answered, the default for any other.
    from zephyrex.extensions.ai_chat import BLL_AI_Chat  # type: ignore[import-not-found]

    levels = {**BLL_AI_Chat.CONTRACT["decide_certainty"], "Combat: start": {"default": 0.55, "strands-e2b": 0.29}}
    monkeypatch.setitem(BLL_AI_Chat.CONTRACT, "decide_certainty", levels)
    assert certainty_level("Combat: start", "another") == 0.55
    assert certain({"choice": "a fight starts", "probability": 0.3, "model": "strands-e2b"}, "Combat: start")
    assert not certain({"choice": "a fight starts", "probability": 0.3, "model": "d1-2b"}, "Combat: start")
