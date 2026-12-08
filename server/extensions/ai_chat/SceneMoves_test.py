# SPDX-License-Identifier: AGPL-3.0-or-later
"""The map step's scene moves leave the round's movers alone (the build83 suite, 2026-11-27: The Boy was moved to the
bar's scene by the movers step, then asked about as missing from the seat's scene and put back beside the seat, every
round, so his token went back and forth between the scenes)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from zephyrex.extensions.ai_chat import BLL_AI_Chat  # type: ignore[import-not-found]

BOY = {"id": "boy", "name": "The Boy", "kind": "person"}


class _Manager:
    """What _scene_moves reads of the AI chat manager: the scene's tokens, the decision model, the requester."""

    def __init__(self, asked: list[str]) -> None:
        self.asked = asked
        self.requester = type("Requester", (), {"id": "user"})()
        self.model_registry = None

    async def _scene_tokens(self, _chat: Any) -> list[str]:
        return []

    async def _decide(self, _purpose: str, _asked: Any, _state: str, questions: dict[str, Any]) -> dict[str, Any]:
        self.asked.extend(questions)
        return {key: {"choice": "has arrived"} for key in questions}

    def _manager(self, _cls: Any) -> Any:
        return None


def _moves(
    monkeypatch: pytest.MonkeyPatch, moved: set[str], fresh: bool = True
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    if fresh:
        # Each test starts with no one asked about on the scene (ARRIVALS_ASKED is shared).
        BLL_AI_Chat.ARRIVALS_ASKED.set("chat:scene:boy", False)
    asked: list[str] = []
    placed: list[str] = []

    async def place_in_scene(_registry: Any, _requester: str, _wiki: Any, person_id: str, _near: Any) -> dict[str, Any]:
        placed.append(person_id)
        return {"placed": True}

    monkeypatch.setattr(BLL_AI_Chat, "place_in_scene", place_in_scene)
    monkeypatch.setattr(BLL_AI_Chat, "wiki_campaign_for", lambda _manager, _campaign: "wiki")
    monkeypatch.setattr(BLL_AI_Chat, "loaded_ability", lambda _registry, _ext, _name: None)
    chat = type("Chat", (), {"campaign_id": "c", "id": "chat"})()
    turns = [{"content": "The Boy hurries off to refill the tankards at the bar."}]
    moves = asyncio.run(
        BLL_AI_Chat.AIChatManager._scene_moves(
            _Manager(asked), None, chat, {"id": "scene"}, turns, [BOY], "seat", moved
        )
    )
    return moves, asked, placed


def test_a_person_the_movers_step_just_moved_is_left_where_it_put_them(monkeypatch: pytest.MonkeyPatch) -> None:
    moves, asked, placed = _moves(monkeypatch, {"boy"})
    assert (moves, asked, placed) == ([], [], [])


def test_a_person_named_and_not_moved_is_still_asked_about(monkeypatch: pytest.MonkeyPatch) -> None:
    moves, asked, placed = _moves(monkeypatch, set())
    assert asked == ["scene_boy"]
    assert placed == ["boy"]
    assert moves[0]["person_id"] == "boy" and moves[0]["change"] == "arrived"


def test_whether_someone_arrived_is_asked_once_per_scene(monkeypatch: pytest.MonkeyPatch) -> None:
    # The operator, 2026-12-08: "Why are you running arrival decisions on people already present?" The Missing
    # Merchant's parlour talk asked "has arrived" for everyone in it every round, the VTT's scene being the docks and no
    # placement taking. Asked once on a scene, a person isn't asked again there, placed or not.
    _, first, _ = _moves(monkeypatch, set())
    _, again, _ = _moves(monkeypatch, set(), fresh=False)
    assert (first, again) == (["scene_boy"], [])


def test_someone_speaking_in_the_round_is_put_on_the_scene_unasked(monkeypatch: pytest.MonkeyPatch) -> None:
    # The operator, 2026-12-08 ("Why are you running arrival decisions on people already present?"): Delphine spoke in
    # the parlour, her token elsewhere, and was asked "has arrived" every round. Speaking, she is placed, nothing asked.
    BLL_AI_Chat.ARRIVALS_ASKED.set("chat:scene:boy", False)
    asked: list[str] = []
    placed: list[str] = []

    async def place_in_scene(_registry: Any, _requester: str, _wiki: Any, person_id: str, _near: Any) -> dict[str, Any]:
        placed.append(person_id)
        return {"placed": True}

    monkeypatch.setattr(BLL_AI_Chat, "place_in_scene", place_in_scene)
    monkeypatch.setattr(BLL_AI_Chat, "wiki_campaign_for", lambda _manager, _campaign: "wiki")
    monkeypatch.setattr(BLL_AI_Chat, "loaded_ability", lambda _registry, _ext, _name: None)
    chat = type("Chat", (), {"campaign_id": "c", "id": "chat"})()
    turns = [{"role": "character", "speaker_character_id": "boy", "content": "The Boy: \"More ale, sirs?\""}]
    moves = asyncio.run(
        BLL_AI_Chat.AIChatManager._scene_moves(
            _Manager(asked), None, chat, {"id": "scene"}, turns, [BOY], "seat", set()
        )
    )
    assert (asked, placed) == ([], ["boy"])
    assert moves[0]["change"] == "arrived" and moves[0]["applied"]
