# SPDX-License-Identifier: AGPL-3.0-or-later
"""Who a fight line has strike whom (run100's brakka, chat e203a515: Brannoc Two-Fists, swung at as "the half-orc" and
swinging at "your head", came out friendly, and no fight started)."""

from __future__ import annotations

from zephyrex.extensions.ai_chat.BLL_AI_Combat import seen_as_in  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.CombatTurn import assailed, assaults  # type: ignore[import-not-found]

PEOPLE = [
    {"id": "brakka", "name": "Brakka Ironmantle", "aliases": []},
    {"id": "fennick", "name": "Fennick Quill", "aliases": []},
    {"id": "brannoc", "name": "Brannoc Two-Fists", "aliases": ["the half-orc dockhand"]},
    {"id": "mags", "name": "Mags Thornbury", "aliases": ["the barrel-armed landlady"]},
]
PARTY = ["brakka", "fennick"]


def test_the_party_striking_someone_seen_by_part_of_how_the_party_sees_them_sets_them_against_it() -> None:
    line = (
        "Brakka Ironmantle pulls her warhammer off her back in the middle of the common room and swings it at the "
        "half-orc."
    )
    assert seen_as_in(line, PEOPLE) == {"brannoc"}
    pairs = assaults(line, PEOPLE, PARTY, seen_as_in)
    assert pairs == [("brakka", "brannoc")]
    assert assailed(pairs, PARTY) == ["brannoc"]


def test_someone_striking_at_you_is_against_the_party() -> None:
    line = 'Brannoc Two-Fists (to everyone): "You..." Brannoc Two-Fists swings a meaty fist at your head.'
    pairs = assaults(line, PEOPLE, PARTY, seen_as_in)
    assert ("brannoc", "brakka") in pairs and ("brannoc", "fennick") in pairs
    assert assailed(pairs, PARTY) == ["brannoc"]
    # By how the party sees them, too.
    assert assailed(
        assaults("The barrel-armed landlady swings her cudgel at Fennick Quill.", PEOPLE, PARTY), PARTY
    ) == ["mags"]


def test_no_blow_or_no_one_named_sets_no_one_against_the_party() -> None:
    for line in (
        "Mags Thornbury slams a tankard down on the bar.",
        "Brannoc Two-Fists laughs at your joke.",
        "Someone swings a chair at the window.",
        "Brakka Ironmantle swings at the shadows.",
    ):
        assert assailed(assaults(line, PEOPLE, PARTY, seen_as_in), PARTY) == [], line
    # A word shared by two people names neither.
    two = [*PEOPLE, {"id": "dock", "name": "Old Wim", "aliases": ["the dockhand at the gate"]}]
    assert seen_as_in("Fennick Quill throws a bottle at the dockhand.", two) == set()
