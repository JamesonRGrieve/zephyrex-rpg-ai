# SPDX-License-Identifier: AGPL-3.0-or-later
"""Large actions need a confident decision (the operator, 2026-11-25: "Perhaps large actions like npc creation should
require a higher certainty?", of the wooden bar authored as an NPC at 0.504 against none)."""

from __future__ import annotations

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
    assert not certain({"choice": "talking or bargaining calmly", "probability": 0.15}, "Combat: over")
    assert certain({"choice": "talking or bargaining calmly", "probability": 0.21}, "Combat: over")
