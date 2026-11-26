# SPDX-License-Identifier: AGPL-3.0-or-later
"""Who the party knows by name (WikiReads.naming_for; the operator, 2026-11-25: "NPCs should have generic descriptions
unless the player knows their name"): the wiki's known_names party, plus the party's own companions and the seat,
which are always known (build65's gate: the chat's own engineer read as "a stranger"); everyone known without the
wiki's read."""

from typing import Any
from unittest.mock import patch

from zephyrex.extensions.ai_chat import WikiReads  # type: ignore[import-not-found]

WORLD: list[dict[str, Any]] = [
    {"id": "ada", "kind": "person", "name": "Ada", "unnamed_as": "an engineer"},
    {"id": "mags", "kind": "person", "name": "Mags Thornbury", "unnamed_as": "the hooded woman"},
    {"id": "seat", "kind": "person", "name": "Fennick Quill", "unnamed_as": "a halfling"},
    {"id": "inn", "kind": "location", "name": "The Leaning Lantern"},
]


def _known(answer: Any, company: list[str]) -> dict[str, bool]:
    read = None if answer is None else (lambda *_args: answer)
    with patch.object(WikiReads, "loaded_ability", lambda *_args: read):
        rows = WikiReads.naming_for(object(), "u1", "c1", WORLD, company)
    return {row["id"]: row["known"] for row in rows}


def test_a_stranger_is_unknown_and_the_party_and_seat_are_known() -> None:
    # A party (a PC: "ada"): whom it hasn't learned is a stranger; the seat is known.
    assert _known({"party": ["ada"], "by_pc": {}}, ["seat"]) == {"ada": True, "mags": False, "seat": True}


def test_a_campaign_with_no_party_knows_everyone() -> None:
    # No PCs, no party to learn names (the gate, 2026-11-26: a sandbox character shown as "a stranger").
    assert _known({"party": [], "by_pc": {}}, ["seat"]) == {"ada": True, "mags": True, "seat": True}


def test_a_name_the_party_learned_is_known() -> None:
    assert _known({"party": ["mags"], "by_pc": {}}, ["seat"])["mags"] is True


def test_without_the_wikis_read_everyone_is_known() -> None:
    assert _known(None, []) == {"ada": True, "mags": True, "seat": True}


def test_each_person_carries_their_description_and_places_are_left_out() -> None:
    with patch.object(WikiReads, "loaded_ability", lambda *_args: None):
        rows = WikiReads.naming_for(object(), "u1", "c1", WORLD)
    assert {row["id"]: row["unnamed_as"] for row in rows} == {
        "ada": "an engineer",
        "mags": "the hooded woman",
        "seat": "a halfling",
    }
