# SPDX-License-Identifier: AGPL-3.0-or-later
"""An attack's outcomes, as the VTT states them before the roll (the operator, 2026-12-13: "I need to see the possible
outcomes of every dice roll"; Zephyrex VTT 81fe4fb's combat_options actions[].outcomes)."""

from __future__ import annotations

from zephyrex.extensions.ai_chat.BLL_AI_Combat import attack_stakes  # type: ignore[import-not-found]

SAID = {
    "target_ac": 16,
    "save_dc": None,
    "hit_at": "AC 16: a total of 16 or more hits (+5 to hit: a d20 of 11 or more)",
    "on_hit": "1d8+3 slashing damage",
    "on_miss": "No damage",
    "on_crit": "A natural 20 hits whatever the total, and the damage dice roll 2 times: 2d8+3 slashing damage",
    "on_fumble": "A natural 1 misses whatever the total",
}
OPTIONS = {
    "actions": [
        {"id": "longsword", "name": "Longsword", "outcomes": {"guard": SAID}},
        {"id": "fire-bolt", "name": "Fire Bolt"},
    ]
}


def test_the_chosen_attack_against_its_first_target_is_stated() -> None:
    assert attack_stakes(OPTIONS, "longsword", ["guard", "other"]) == {"action": "Longsword", **SAID}


def test_an_attack_the_vtt_states_nothing_for_has_none() -> None:
    assert attack_stakes(OPTIONS, "fire-bolt", ["guard"]) is None
    assert attack_stakes(OPTIONS, "longsword", ["someone else"]) is None
    assert attack_stakes(OPTIONS, "longsword", []) is None
    assert attack_stakes({}, "longsword", ["guard"]) is None
