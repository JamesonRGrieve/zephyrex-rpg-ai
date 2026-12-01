# SPDX-License-Identifier: AGPL-3.0-or-later
"""Who is the party when a fight starts (BLL_AI_Combat.party_ids)."""

from __future__ import annotations

from zephyrex.extensions.ai_chat.BLL_AI_Combat import party_ids  # type: ignore[import-not-found]

FOUND = [
    {"id": "wren", "name": "Wren Ashfield", "kind": "person", "person_kind": "pc"},
    {"id": "durgan", "name": "Durgan Coalbeard", "kind": "person", "person_kind": "pc"},
    {"id": "gnawer", "name": "The Gnawer", "kind": "person", "person_kind": "monster"},
    {"id": "tomas", "name": "Father Tomas Leigh", "kind": "person", "person_kind": "npc"},
    {"id": "old", "name": "An older record", "kind": "person"},
]


def test_a_cast_monster_or_npc_is_never_party() -> None:
    # build90's suite, The Crypt of the Pale Bishop: the ghoul in the cast left no foe on the scene.
    members = {"wren", "durgan", "gnawer", "tomas", "old"}
    assert party_ids(FOUND, "wren", members, set()) == ["wren", "durgan", "old"]


def test_a_cast_member_of_unknown_kind_is_party_unless_brought_in_to_attack() -> None:
    assert "old" not in party_ids(FOUND, "wren", {"old"}, {"old"})
    assert party_ids(FOUND, None, set(), set()) == ["wren", "durgan"]
