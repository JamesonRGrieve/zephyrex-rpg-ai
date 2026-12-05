# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everyone who can fight has a sheet before the encounter opens (run100's pell, chat 8a8a8ef6: the cellar raid's one
foe, Delia Marsh, had no sheet, fought at hp None, and the fight never ended)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi import HTTPException
from zephyrex.extensions.ai_chat import BLL_AI_Combat, WikiReads  # type: ignore[import-not-found]


def test_each_unsheeted_npc_about_to_fight_gets_a_sheet_once(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[str, str, str]] = []

    async def npc_sheet(_registry: Any, _requester: str, person_id: str, role: str, hint: str) -> dict[str, Any]:
        asked.append((person_id, role, hint))
        if person_id == "mags":
            raise HTTPException(status_code=422, detail="Mags Thornbury already has a sheet")
        return {"sheet": {"person_id": person_id, "hp": 11}}

    monkeypatch.setattr(WikiReads, "npc_sheet", npc_sheet)
    monkeypatch.setattr(BLL_AI_Combat, "_SHEETED", set())
    found = [
        {"id": "delia", "name": "Delia Marsh", "person_kind": "npc", "summary": "a smuggler's lookout"},
        {"id": "mags", "name": "Mags Thornbury", "person_kind": "npc", "unnamed_as": "the barrel-armed landlady"},
        {"id": "goblins", "name": "Hollowroot Goblins", "kind": "monster"},
        {"id": "fennick", "name": "Fennick Quill", "person_kind": "pc"},
        {"id": "tam", "name": "Tam Quickfoot", "person_kind": "npc"},
        {"id": "lantern", "name": "The Lantern", "kind": "place"},
    ]
    built = asyncio.run(BLL_AI_Combat.sheet_the_unsheeted(None, "u1", found, ["fennick", "tam"]))
    # Built for the unsheeted foes; Mags's sheet (422) kept; the party and a place never asked.
    assert built == ["delia", "goblins"]
    assert [one[0] for one in asked] == ["delia", "mags", "goblins"]
    # By how the party sees them where there is one, the VTT's hint from their summary.
    assert asked[0] == ("delia", "a smuggler's lookout", "a smuggler's lookout")
    assert asked[1][1] == "the barrel-armed landlady"
    # Asked once: the next fight asks no one again.
    asyncio.run(BLL_AI_Combat.sheet_the_unsheeted(None, "u1", found, ["fennick", "tam"]))
    assert len(asked) == 3
