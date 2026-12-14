# SPDX-License-Identifier: AGPL-3.0-or-later
"""The world read once per requester's campaign, then only what changed since (Self Hosted AI, 2026-11-22)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from zephyrex.extensions.ai_chat import WikiReads  # type: ignore[import-not-found]


def test_the_world_is_read_whole_once_then_only_its_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[datetime | None] = []
    pages = [
        [
            {"id": "bar", "name": "The Barkeep", "deleted": False},
            {"id": "rest", "name": "River's Rest", "deleted": False},
        ],
        [{"id": "bar", "name": "The Barkeep", "deleted": True}],
    ]

    def world_entities(_registry: Any, _requester: str, _campaign: str, **page: Any) -> dict[str, Any]:
        asked.append(page["since"])
        return {"world_entities": pages[len(asked) - 1], "next": None}

    monkeypatch.setattr(WikiReads, "loaded_ability", lambda _registry, _ext, _name: world_entities)
    monkeypatch.setattr(WikiReads, "_WORLD", {})
    first = WikiReads.world_entities_page(None, "u1", "c1")
    assert [one["id"] for one in first] == ["bar", "rest"]
    again = WikiReads.world_entities_page(None, "u1", "c1")
    # The second read asks only for changes since the first, and a tombstone replaces its record.
    assert asked[0] is None and isinstance(asked[1], datetime)
    assert [(one["id"], one["deleted"]) for one in again] == [("bar", True), ("rest", False)]


def test_two_builds_in_one_turn_read_the_world_once(monkeypatch: pytest.MonkeyPatch) -> None:
    # The operator, 2026-11-22: "Context injection should be the same for every prompt in a turn".
    calls: list[Any] = []

    def world_entities(_registry: Any, _requester: str, _campaign: str, **page: Any) -> dict[str, Any]:
        calls.append(page["since"])
        barkeep = {"id": "bar", "kind": "person", "name": "The Barkeep", "deleted": False}
        return {"world_entities": [barkeep], "next": None}

    monkeypatch.setattr(WikiReads, "loaded_ability", lambda _registry, _ext, _name: world_entities)
    monkeypatch.setattr(WikiReads, "_WORLD", {})
    first = WikiReads.persons_for_turn(None, "u1", "chat1", "line1", "c1", ["bar"])
    again = WikiReads.persons_for_turn(None, "u1", "chat1", "line1", "c1", ["bar"])
    assert first == again and len(calls) == 1
    # A new line of the person's is a new turn: read again (only what changed since).
    WikiReads.persons_for_turn(None, "u1", "chat1", "line2", "c1", ["bar"])
    assert len(calls) == 2
    # A change rpg-ai makes to the wiki starts the turn's world over.
    WikiReads.forget_turns()
    WikiReads.persons_for_turn(None, "u1", "chat1", "line2", "c1", ["bar"])
    assert len(calls) == 3


def test_an_authored_npc_is_placed_beside_the_seat(monkeypatch: pytest.MonkeyPatch) -> None:
    # Zephyrex RPG, 2026-11-22: author_npc puts the new NPC on the current scene beside the seat's character.
    import asyncio

    placed: list[Any] = []

    async def current_scene(_requester: str, campaign_id: str) -> dict[str, Any]:
        return {"id": f"scene-of-{campaign_id}"}

    async def place_person(
        _requester: str, scene_id: str, person_id: str, near_person_id: str | None = None
    ) -> dict[str, Any]:
        placed.append((scene_id, person_id, near_person_id))
        return {"person_id": person_id, "scene_id": scene_id, "token_id": "t1"}

    abilities = {"current_scene": current_scene, "place_person": place_person}
    monkeypatch.setattr(WikiReads, "loaded_ability", lambda _registry, _ext, name: abilities.get(name))
    done = asyncio.run(WikiReads.place_in_scene(None, "u1", "c1", "barkeeper", "fennick"))
    assert placed == [("scene-of-c1", "barkeeper", "fennick")] and done is not None and done["token_id"] == "t1"


def test_a_turns_lore_is_searched_once(monkeypatch: pytest.MonkeyPatch) -> None:
    # The operator's hybrid retrieval, 2026-11-22: the wiki's lore_search, once a turn.
    searched: list[str] = []

    def lore_search(_registry: Any, _requester: str, _campaign: str, text: str, **_budget: Any) -> dict[str, Any]:
        searched.append(text)
        return {"passages": [{"name": "Owlbear", "text": "A beast of the deep woods."}], "methods": ["fts", "vector"]}

    monkeypatch.setattr(WikiReads, "loaded_ability", lambda _registry, _ext, _name: lore_search)
    first = WikiReads.lore_passages(None, "u1", "chat1", "line1", "c1", "an owlbear")
    again = WikiReads.lore_passages(None, "u1", "chat1", "line1", "c1", "an owlbear, and more")
    assert first == again and searched == ["an owlbear"]


def test_presence_is_who_has_a_token_on_the_current_scene(monkeypatch: pytest.MonkeyPatch) -> None:
    # The operator, 2026-11-23: "Presence comes from the VTT: who is present is who is in the current scene."
    import asyncio

    async def current_scene(_requester: str, _campaign: str) -> dict[str, Any]:
        return {"id": "s1", "background_url": None}

    tokens: list[dict[str, Any]] = [{"token_id": "t1", "entity_id": "mags"}, {"token_id": "t2", "entity_id": None}]

    async def scene_tokens(_requester: str, _scene: str) -> list[dict[str, Any]]:
        return tokens

    found = {"current_scene": current_scene, "scene_tokens": scene_tokens}
    monkeypatch.setattr(WikiReads, "loaded_ability", lambda _registry, _ext, name: found.get(name))
    assert asyncio.run(WikiReads.scene_people(None, "u1", "c1")) == ["mags"]
    tokens.clear()
    assert asyncio.run(WikiReads.scene_people(None, "u1", "c1")) is None
    monkeypatch.setattr(WikiReads, "loaded_ability", lambda _registry, _ext, _name: None)
    assert asyncio.run(WikiReads.scene_people(None, "u1", "c1")) is None


def test_the_party_sees_everyone_on_its_scene(monkeypatch: pytest.MonkeyPatch) -> None:
    # The operator, 2026-12-04: NPCs on the area map only where the party last saw them (the wiki's record_sightings).
    import asyncio

    recorded: list[Any] = []

    def record_sightings(_registry: Any, _requester: str, campaign: str, sightings: list[Any]) -> dict[str, Any]:
        recorded.append((campaign, sightings))
        return {"recorded": len(sightings)}

    monkeypatch.setattr(WikiReads, "loaded_ability", lambda _registry, _ext, name: record_sightings)
    assert asyncio.run(WikiReads.record_sightings(None, "u1", "c1", ["mags", "pell", "mags"], "lantern"))
    assert recorded == [
        ("c1", [{"person_id": "mags", "location_id": "lantern"}, {"person_id": "pell", "location_id": "lantern"}])
    ]
    # No place, no one: nothing recorded.
    assert not asyncio.run(WikiReads.record_sightings(None, "u1", "c1", ["mags"], None))


def test_a_move_reports_the_scene_the_token_landed_on(monkeypatch: pytest.MonkeyPatch) -> None:
    # scen188, 2026-12-12: the seat walked to the Customs House and the table's scene stayed the Leaning Lantern.
    import asyncio

    activated: list[str] = []

    async def pilot_token(_requester: str, person_id: str, location_id: str | None = None) -> dict[str, Any]:
        return {"person_id": person_id, "scene_id": f"scene-of-{location_id}", "location_id": location_id}

    async def activate_scene(_requester: str, scene_id: str) -> dict[str, Any]:
        activated.append(scene_id)
        return {"id": scene_id}

    abilities = {"pilot_token": pilot_token, "activate_scene": activate_scene}
    monkeypatch.setattr(WikiReads, "loaded_ability", lambda _registry, _ext, name: abilities.get(name))
    assert asyncio.run(WikiReads.move_person_to(None, "u1", "fennick", "customs", "the story")) == (
        True,
        "scene-of-customs",
    )
    assert asyncio.run(WikiReads.move_person(None, "u1", "fennick", "customs", "the story")) is True
    assert asyncio.run(WikiReads.activate_scene(None, "u1", "scene-of-customs")) is True
    assert activated == ["scene-of-customs"]
    monkeypatch.setattr(WikiReads, "loaded_ability", lambda _registry, _ext, _name: None)
    assert asyncio.run(WikiReads.move_person_to(None, "u1", "fennick", "customs", "the story")) == (False, None)
    assert asyncio.run(WikiReads.activate_scene(None, "u1", "scene-of-customs")) is False


def test_the_open_hooks_are_those_plot_state_says_are_open(monkeypatch: pytest.MonkeyPatch) -> None:
    # scen201's Tavern Start, 2026-12-14: the narrator never saw The Stranger's Lockbox and invented another job.
    def plot_state(_registry: Any, _requester: str, _campaign: str) -> list[dict[str, Any]]:
        return [
            {"name": "The Stranger's Lockbox", "state": "available", "resolved_at": None, "description": "A lockbox."},
            {"name": "Old Debt", "state": "resolved", "resolved_at": "2026-12-14T00:00:00Z", "description": "Paid."},
            {"name": "The Library", "state": "blocked", "resolved_at": None, "description": "Later."},
            {"name": "The Ledger", "state": "needs_check", "resolved_at": None},
        ]

    monkeypatch.setattr(
        WikiReads, "loaded_ability", lambda _registry, _ext, name: plot_state if name == "plot_state" else None
    )
    assert WikiReads.open_hooks(None, "me", "camp") == [
        {"name": "The Stranger's Lockbox", "description": "A lockbox."},
        {"name": "The Ledger", "description": ""},
    ]
    assert WikiReads.open_hooks(None, "me", None) == []


def test_a_framed_campaigns_hooks_are_its_wiki_campaigns() -> None:
    # scen202's Tavern Start, 2026-12-14: a scenario start always has a frame, the hooks were read only without one, and
    # Ysolde's job was told as a wool run.
    from types import SimpleNamespace

    from zephyrex.extensions.ai_chat.BLL_AI_Chat import hooks_campaign  # type: ignore[import-not-found]

    assert hooks_campaign(SimpleNamespace(wiki_campaign_id="wiki-1"), "frame-1") == "wiki-1"
    assert hooks_campaign(SimpleNamespace(wiki_campaign_id=None), "wiki-2") == "wiki-2"
    assert hooks_campaign(None, "wiki-3") == "wiki-3"
