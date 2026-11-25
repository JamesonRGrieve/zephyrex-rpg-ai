# SPDX-License-Identifier: AGPL-3.0-or-later
"""No foe, no fight (the operator, 2026-11-25, "Wtf was that roll holds line about?"): chat 70652df8's encounter held
the party and a neutral constable, so every AI turn had no one to strike and showed "Corin Ashvale holds."."""

from __future__ import annotations

from zephyrex.extensions.ai_chat.BLL_AI_Combat import may_fight  # type: ignore[import-not-found]

PARTY = ["fennick", "corin"]
PELL = "pell"


def test_the_party_and_a_neutral_bystander_are_no_fight() -> None:
    stances = {"pell": {"stance": "neutral", "hostile_to": []}}
    assert may_fight([*PARTY, PELL], ["fennick", "corin"], stances) is False


def test_the_party_alone_is_no_fight() -> None:
    assert may_fight(PARTY, ["fennick", "corin"], {}) is False


def test_someone_against_the_party_is_a_fight() -> None:
    stances = {"pell": {"stance": "hostile", "hostile_to": ["fennick"]}}
    assert may_fight([*PARTY, PELL], ["fennick", "corin"], stances) is True


def test_someone_not_yet_settled_is_left_to_the_vtt() -> None:
    assert may_fight([*PARTY, PELL], ["fennick", "corin"], {}) is True


def test_a_foe_only_the_vtt_holds_is_a_fight() -> None:
    # CombatTurn_test's p-beast: on the scene with no wiki record, so no stance; the VTT settles it.
    assert may_fight([*PARTY, "p-beast"], ["fennick", "corin"], {}) is True
