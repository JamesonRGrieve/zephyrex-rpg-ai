# SPDX-License-Identifier: AGPL-3.0-or-later
"""An AI-run combatant's turn (the operator, 2026-11-23): picks only among the VTT's combat options."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from zephyrex.extensions import AbstractExtensionProvider
from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat import BLL_AI_Chat, WikiReads  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.CombatTurn import (  # type: ignore[import-not-found]
    action_choice,
    answered_stances,
    combat_pick,
    combat_questions,
    combat_stances,
    defaulted_choices,
    described,
    line_target,
    open_questions,
    settled,
    turns_taken,
)
from zephyrex.testing.factories import create_user

from rpg_ai_app import create

SWORD = {
    "id": "attack:longsword",
    "kind": "attack",
    "name": "Longsword",
    "needs_target": True,
    "targets": ["p-wren", "p-bram"],
    "slot_levels": [],
    "summary": "+5 to hit, 1d8+3 slashing; melee",
}
OPTIONS: dict[str, Any] = {
    "turn": True,
    "action_available": True,
    "reaction": {"available": True, "trigger": None},
    "actions": [SWORD],
    "targets": [
        {"person_id": "p-bram", "name": "Bram", "hostile": False, "hp": 9},
        {"person_id": "p-wren", "name": "Wren", "hostile": True, "hp": 12},
    ],
    "reach": "unchecked",
    "hp": 11,
    "hp_max": 11,
}


def _rules_as_written(server: TestClient, headers: dict[str, str], world: str) -> None:
    """The campaign played by the rules, as a start that chose it keeps it (its frame by wiki_campaign_id): only then
    does a fight open in the VTT (the operator, 2026-12-02)."""
    framed = {"campaign_frame": {"name": "Rules", "wiki_campaign_id": world, "resolution_mode": "mechanical"}}
    assert server.post("/v1/campaign_frame", json=framed, headers=headers).status_code in (200, 201)


def test_a_fight_opens_only_where_the_rules_decide() -> None:
    from zephyrex.extensions.ai_chat.BLL_AI_Combat import fights_in  # type: ignore[import-not-found]

    assert fights_in("mechanical") and fights_in("hybrid")
    assert not fights_in("narrative") and not fights_in(None)


# scen202: the tavern brawl ran on in the Lantern, Brannoc striking Corin, while the seat stood at the Customs House.
def test_a_fight_the_party_has_walked_away_from_is_over() -> None:
    from zephyrex.extensions.ai_chat.BLL_AI_Combat import left_the_fight  # type: ignore[import-not-found]

    assert left_the_fight({"scene_id": "lantern"}, {"id": "customs-house"})
    assert not left_the_fight({"scene_id": "lantern"}, {"id": "lantern"})
    # Unknown either side: the fight's own reads decide.
    assert not left_the_fight({"scene_id": None}, {"id": "customs-house"})
    assert not left_the_fight({"scene_id": "lantern"}, None)


def test_the_questions_offer_only_the_vtts_actions_and_targets() -> None:
    questions, by_action, by_target = combat_questions(OPTIONS, "Guard", "A tired gate guard.")
    assert set(questions["action"]["criteria"]) == {"Longsword", "hold"}
    assert list(questions["target"]["criteria"]) == ["Wren", "Bram"]  # the hostile first
    assert "isn't checked" in questions["target"]["instructions"]
    assert by_action == {"Longsword": "attack:longsword"} and by_target == {"Wren": "p-wren", "Bram": "p-bram"}
    assert combat_questions({**OPTIONS, "turn": False}, "Guard", "") == ({}, {}, {})
    assert combat_questions({**OPTIONS, "action_available": False}, "Guard", "") == ({}, {}, {})


def test_a_target_is_said_with_how_the_party_sees_them() -> None:
    # scen198's described: "shoves her [the landlady] back into the bar" scored Mags Thornbury, listed by name alone,
    # below the top four (contract combat_turn.$target_seen_as).
    seen = {"p-wren": ["the barrel-armed landlady", "Wren", "", "The Barrel-Armed Landlady", "Mags"]}
    questions, _by_action, _by_target = combat_questions(OPTIONS, "Guard", "", True, seen)
    assert questions["target"]["criteria"] == {
        "Wren": "against Guard's side; seen as the barrel-armed landlady, Mags",
        "Bram": "on Guard's side",
    }


def test_a_target_is_with_against_or_apart() -> None:
    # scen198's described: every target not flagged hostile was said "on Garrow Venn's side", the neutral landlady and
    # bystanders with them (contract combat_turn.$target_described).
    from zephyrex.extensions.ai_chat.CombatTurn import side_toward

    assert side_toward("friendly", "neutral", False) == "apart"
    assert side_toward("friendly", "friendly", False) == "friendly"
    assert side_toward("hostile", "hostile", False) == "friendly"
    assert side_toward("neutral", "neutral", False) == "apart"
    assert side_toward("friendly", "friendly", True) == "hostile"
    assert side_toward(None, "friendly", False) == "apart"
    questions, _by_action, _by_target = combat_questions(
        OPTIONS, "Guard", "", True, None, {"p-wren": "hostile", "p-bram": "apart"}
    )
    assert questions["target"]["criteria"] == {
        "Wren": "against Guard's side",
        "Bram": "neither with Guard nor against them",
    }


def test_each_action_is_said_in_words_before_its_numbers() -> None:
    # run103's brakka: "swings her warhammer" scored hold 0.72 against a Warhammer described only by its numbers.
    questions, _by_action, _by_target = combat_questions(OPTIONS, "Guard", "", True)
    longsword = questions["action"]["criteria"]["Longsword"]
    assert longsword == "an attack with the longsword (+5 to hit, 1d8+3 slashing; melee)"
    assert "unarmed" not in questions["action"]["criteria"]["hold"]
    assert questions["target"]["criteria"] == {"Wren": "against Guard's side", "Bram": "on Guard's side"}
    assert described({"kind": "spell", "name": "Fire Bolt", "summary": "1d10 fire; range 120 ft"}) == (
        "casting Fire Bolt (1d10 fire; range 120 ft)"
    )
    assert described({"kind": "other", "name": "Dash", "summary": ""}) == "Dash"


def test_an_unarmed_strike_is_said_as_the_kicks_shoves_and_trips_it_covers() -> None:
    # scen200 (2026-12-14): "knocks the half-orc's mate off his feet" was a Shortsword (0.31 against 0.27), and a kick
    # and a punch held (0.43), with Unarmed Strike said only as "an attack with the unarmed strike".
    said = described({"kind": "attack", "name": "Unarmed Strike", "summary": "+3 to hit, 1+1 bludgeoning; melee"})
    assert said.endswith("(+3 to hit, 1+1 bludgeoning; melee)")
    assert all(word in said for word in ("kick", "shove", "trip"))


def test_beside_the_vtts_grapple_and_shoves_an_unarmed_strike_is_blows_only() -> None:
    # Zephyrex VTT 43b6e05 (kind "unarmed"): replayed, the trip went to Shove (knock prone) 0.52, the grab and heave to
    # Grapple 0.64, the kick and punch stayed Unarmed Strike 0.89 (contract combat_turn.$action_beside_unarmed).
    strike = {"id": "attack:unarmed", "kind": "attack", "name": "Unarmed Strike", "summary": "+3 to hit; melee"}
    shove = {"id": "unarmed:shove-prone", "kind": "unarmed", "name": "Shove (knock prone)", "summary": ""}
    options = {"turn": True, "action_available": True, "actions": [strike, shove], "targets": []}
    criteria = combat_questions(options, "Fennick Quill", "")[0]["action"]["criteria"]
    assert "trip" not in criteria["Unarmed Strike"] and "kick" in criteria["Unarmed Strike"]
    assert "off their feet" in criteria["Shove (knock prone)"]
    assert "trip" in described(strike)


def test_a_pick_outside_the_options_holds() -> None:
    _questions, by_action, by_target = combat_questions(OPTIONS, "Guard", "")
    answers = {"action": {"choice": "Longsword"}, "target": {"choice": "Wren"}}
    picked = combat_pick(answers, OPTIONS, by_action, by_target)
    assert picked == {"action_id": "attack:longsword", "target_ids": ["p-wren"]}
    assert combat_pick({"action": {"choice": "hold"}}, OPTIONS, by_action, by_target) is None
    assert combat_pick({"action": {"choice": "Fireball"}}, OPTIONS, by_action, by_target) is None
    stranger = {"action": {"choice": "Longsword"}, "target": {"choice": "Mags"}}
    assert combat_pick(stranger, OPTIONS, by_action, by_target) is None


def test_a_line_naming_no_one_in_the_fight_is_never_aimed_by_a_guess() -> None:
    # run99's chaos-corin: "casts fire bolt at the half-orc", no half-orc among the combatants, struck Ysolde at 0.19.
    _questions, by_action, by_target = combat_questions(OPTIONS, "Guard", "", True)
    guess = {"action": {"choice": "Longsword"}, "target": {"choice": "Wren", "probability": 0.19}}
    assert combat_pick(guess, OPTIONS, by_action, by_target, "swings at the half-orc.") is None
    sure = {"action": {"choice": "Longsword"}, "target": {"choice": "Wren", "probability": 0.8}}
    assert combat_pick(sure, OPTIONS, by_action, by_target, "swings at the half-orc.") == {
        "action_id": "attack:longsword",
        "target_ids": ["p-wren"],
    }


def test_a_line_names_one_of_a_group_by_its_singular() -> None:
    # run99's Pell: "swings his cudgel at the nearest riverman" never matched "Ysolde's Rivermen".
    targets = [{"person_id": "r", "name": "Ysolde's Rivermen"}, {"person_id": "d", "name": "Delia Marsh"}]
    assert line_target("swings his cudgel at the nearest riverman", targets, {}, "Constable Dunstan Pell") == "r"


@pytest.fixture(scope="module")
def server() -> Iterator[TestClient]:
    yield TestClient(create())


def test_the_route_resolves_the_pick_through_the_vtt(server: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    user = create_user(server)  # type: ignore[no-untyped-call]
    headers = {"Authorization": f"Bearer {user.jwt}"}
    world = server.post("/v1/campaign", json={"campaign": {"name": "Gate"}}, headers=headers).json()["campaign"]["id"]
    guard = server.post(
        "/v1/person", json={"person": {"name": "Guard", "kind": "npc", "campaign_id": world}}, headers=headers
    ).json()["person"]
    made = {"chat": {"title": "Gate", "character_ids": [guard["id"]], "campaign_id": world}}
    chat = server.post("/v1/chat", json=made, headers=headers).json()["chat"]
    taken: list[tuple[str, list[str]]] = []

    async def combat_options(_requester: str, _encounter: str, _person: str) -> dict[str, Any]:
        return OPTIONS

    async def take_combat_action(
        _requester: str, _encounter: str, _person: str, action_id: str, target_ids: list[str] | None = None
    ) -> dict[str, Any]:
        taken.append((action_id, list(target_ids or [])))
        return {"hit": True, "roll": 14, "total": 19, "damage": 7, "target_hp": 5, "target_defeated": False}

    abilities = {"combat_options": combat_options, "take_combat_action": take_combat_action}
    monkeypatch.setattr(AbstractExtensionProvider, "loaded_ability", lambda _registry, _ext, name: abilities.get(name))
    monkeypatch.setattr(WikiReads, "world_entities_by_id", lambda _r, _u, ids: [{"id": ids[0], "name": "Guard"}])

    async def decide(_self: Any, purpose: str, _asked: Any, _state: str, questions: dict[str, Any]) -> dict[str, Any]:
        assert purpose == "Combat: turn" and set(questions) == {"action", "target"}
        return {"action": {"choice": "Longsword"}, "target": {"choice": "Wren"}}

    monkeypatch.setattr(BLL_AI_Chat.AIChatManager, "_decide", decide)
    asked = {"combat_turn": {"chat_id": chat["id"], "encounter_id": "e1", "person_id": guard["id"]}}
    answer = server.post("/v1/ai_chat/combat_turn", json=asked, headers=headers)
    assert answer.status_code == 200, answer.text
    turn = answer.json()["combat_turn"]
    assert turn["acted"] is True and turn["result"]["damage"] == 7
    assert taken == [("attack:longsword", ["p-wren"])]


def test_a_fight_the_story_starts_opens_the_vtts_encounter(server: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # Live run 4 (Zephyrex RPG, 2026-11-23): "Roll initiative!" opened no encounter.
    user = create_user(server)  # type: ignore[no-untyped-call]
    headers = {"Authorization": f"Bearer {user.jwt}"}
    world = server.post("/v1/campaign", json={"campaign": {"name": "River"}}, headers=headers).json()["campaign"]["id"]
    _rules_as_written(server, headers, world)
    tam = server.post(
        "/v1/person", json={"person": {"name": "Tam", "kind": "npc", "campaign_id": world}}, headers=headers
    ).json()["person"]
    made = {"chat": {"title": "River", "character_ids": [tam["id"]], "campaign_id": world}}
    chat = server.post("/v1/chat", json=made, headers=headers).json()["chat"]
    shout = "It heaves itself out at Tam. Roll initiative!"
    said = {"chat_message": {"chat_id": chat["id"], "role": "user", "swipes": [shout]}}
    line = server.post("/v1/chat_message", json=said, headers=headers).json()["chat_message"]
    opened: list[dict[str, Any]] = []

    async def current_encounter(_requester: str, _campaign: str) -> None:
        return None

    async def start_encounter(_requester: str, campaign_id: str, **fields: Any) -> dict[str, Any]:
        opened.append({"campaign_id": campaign_id, **fields})
        return {"id": "e1"}

    async def roll_initiative(_requester: str, _encounter: str) -> dict[str, Any]:
        return {}

    async def start_combat(_requester: str, _encounter: str) -> dict[str, Any]:
        return {"status": "running", "round": 1, "current_combatant_id": "x"}

    found = {
        "current_encounter": current_encounter,
        "start_encounter": start_encounter,
        "roll_initiative": roll_initiative,
        "start_combat": start_combat,
    }
    monkeypatch.setattr(AbstractExtensionProvider, "loaded_ability", lambda _registry, _ext, name: found.get(name))

    async def scene(_registry: Any, _requester: str, _campaign: str | None) -> dict[str, Any]:
        return {"id": "s1"}

    async def people(_registry: Any, _requester: str, _campaign: str | None) -> list[str]:
        return [tam["id"], "p-beast"]

    monkeypatch.setattr(WikiReads, "scene_now", scene)
    monkeypatch.setattr(WikiReads, "scene_people", people)

    async def decide(_self: Any, purpose: str, _asked: Any, state: str, _questions: dict[str, Any]) -> dict[str, Any]:
        assert purpose in ("Combat: start", "Combat: disposition") and "Roll initiative" in state
        return {"fight": {"choice": "a fight starts"}}

    monkeypatch.setattr(BLL_AI_Chat.AIChatManager, "_decide", decide)
    asked = {"combat_check": {"chat_id": chat["id"], "leaf_id": line["id"]}}
    answer = server.post("/v1/ai_chat/combat_check", json=asked, headers=headers)
    assert answer.status_code == 200, answer.text
    assert answer.json()["combat_check"]["started"] is True and answer.json()["combat_check"]["encounter_id"] == "e1"
    assert opened == [{"campaign_id": world, "scene_id": "s1", "person_ids": [tam["id"], "p-beast"]}]


def test_a_fight_the_vtt_cant_start_is_said_and_a_stuck_one_is_started(
    server: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Zephyrex RPG's live run, chat 54763f15: pregens without sheets rolled no initiative, the VTT refused to
    # start, and the encounter sat in setup at round 0 while combat_check said started.
    from fastapi import HTTPException

    user = create_user(server)  # type: ignore[no-untyped-call]
    headers = {"Authorization": f"Bearer {user.jwt}"}
    world = server.post("/v1/campaign", json={"campaign": {"name": "Mill"}}, headers=headers).json()["campaign"]["id"]
    _rules_as_written(server, headers, world)
    brenna = server.post(
        "/v1/person", json={"person": {"name": "Brenna", "kind": "pc", "campaign_id": world}}, headers=headers
    ).json()["person"]
    made = {"chat": {"title": "Mill", "character_ids": [brenna["id"]], "campaign_id": world}}
    chat = server.post("/v1/chat", json=made, headers=headers).json()["chat"]
    said = {"chat_message": {"chat_id": chat["id"], "role": "user", "swipes": ["I strike at the drowned thing."]}}
    line = server.post("/v1/chat_message", json=said, headers=headers).json()["chat_message"]
    state: dict[str, Any] = {"current": None, "opened": [], "ended": [], "started": []}

    async def current_encounter(_requester: str, _campaign: str) -> Any:
        return state["current"]

    async def start_encounter(_requester: str, _campaign: str, **_fields: Any) -> dict[str, Any]:
        state["opened"].append("e1")
        return {"id": "e1"}

    async def roll_initiative(_requester: str, _encounter: str) -> dict[str, Any]:
        return {"unrolled": [{"name": "Brenna", "reason": "No character to roll for"}]}

    async def start_combat(_requester: str, encounter: str) -> dict[str, Any]:
        if encounter == "e1":
            raise HTTPException(status_code=422, detail={"message": "Roll or set initiative first for: Brenna"})
        state["started"].append(encounter)
        return {"id": encounter, "status": "running", "round": 1, "current_combatant_id": "c1"}

    async def end_encounter(_requester: str, encounter: str) -> dict[str, Any]:
        state["ended"].append(encounter)
        return {}

    found = {
        "current_encounter": current_encounter,
        "start_encounter": start_encounter,
        "roll_initiative": roll_initiative,
        "start_combat": start_combat,
        "end_encounter": end_encounter,
    }
    monkeypatch.setattr(AbstractExtensionProvider, "loaded_ability", lambda _registry, _ext, name: found.get(name))

    async def scene(_registry: Any, _requester: str, _campaign: str | None) -> dict[str, Any]:
        return {"id": "s1"}

    async def people(_registry: Any, _requester: str, _campaign: str | None) -> list[str]:
        # The drowned thing on the scene too: a fight with no foe in it isn't started (MayFight_test).
        return [brenna["id"], "p-drowned"]

    monkeypatch.setattr(WikiReads, "scene_now", scene)
    monkeypatch.setattr(WikiReads, "scene_people", people)

    async def decide(_self: Any, _purpose: str, _asked: Any, _state: str, _questions: dict[str, Any]) -> Any:
        return {"fight": {"choice": "a fight starts"}}

    monkeypatch.setattr(BLL_AI_Chat.AIChatManager, "_decide", decide)
    asked = {"combat_check": {"chat_id": chat["id"], "leaf_id": line["id"]}}
    refused = server.post("/v1/ai_chat/combat_check", json=asked, headers=headers).json()["combat_check"]
    assert refused["started"] is False and refused["encounter_id"] is None
    assert "Roll or set initiative first for: Brenna" in refused["reason"]
    assert "Brenna: No character to roll for" in refused["reason"]
    assert state["ended"] == ["e1"]
    # One left in setup (the GM's, or a start that couldn't be ended) is started, never "already".
    state["current"] = {"id": "e2", "status": "setup", "round": 0}
    started = server.post("/v1/ai_chat/combat_check", json=asked, headers=headers).json()["combat_check"]
    assert started["started"] is True and started["encounter_id"] == "e2"
    assert state["started"] == ["e2"] and state["opened"] == ["e1"]


def test_the_persons_line_is_read_for_its_action(server: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # Zephyrex RPG's r47 (chat 20845cf2): "I draw my sword and strike at it" was never resolved.
    user = create_user(server)  # type: ignore[no-untyped-call]
    headers = {"Authorization": f"Bearer {user.jwt}"}
    world = server.post("/v1/campaign", json={"campaign": {"name": "Mill"}}, headers=headers).json()["campaign"]["id"]
    brenna = server.post(
        "/v1/person", json={"person": {"name": "Brenna", "kind": "pc", "campaign_id": world}}, headers=headers
    ).json()["person"]
    made = {"chat": {"title": "Mill", "character_ids": [brenna["id"]], "campaign_id": world}}
    chat = server.post("/v1/chat", json=made, headers=headers).json()["chat"]
    said = {"chat_message": {"chat_id": chat["id"], "role": "user", "swipes": ["I draw my sword and strike at it."]}}
    line = server.post("/v1/chat_message", json=said, headers=headers).json()["chat_message"]
    taken: list[tuple[str, list[str]]] = []
    passed: list[str] = []
    read: list[tuple[str, str, str]] = []

    async def combat_options(_requester: str, _encounter: str, _person: str) -> dict[str, Any]:
        return OPTIONS

    async def take_combat_action(
        _requester: str, _encounter: str, _person: str, action_id: str, target_ids: list[str] | None = None
    ) -> dict[str, Any]:
        taken.append((action_id, list(target_ids or [])))
        return {"hit": True, "roll": 17, "damage": 6}

    async def next_turn(_requester: str, encounter: str) -> dict[str, Any]:
        passed.append(encounter)
        return {}

    abilities = {"combat_options": combat_options, "take_combat_action": take_combat_action, "next_turn": next_turn}
    monkeypatch.setattr(AbstractExtensionProvider, "loaded_ability", lambda _registry, _ext, name: abilities.get(name))
    monkeypatch.setattr(WikiReads, "world_entities_by_id", lambda _r, _u, ids: [{"id": ids[0], "name": "Brenna"}])
    picks = [{"action": {"choice": "Longsword"}, "target": {"choice": "Wren"}}, {"action": {"choice": "hold"}}]

    async def decide(_self: Any, purpose: str, _asked: Any, state: str, questions: dict[str, Any]) -> Any:
        read.append((purpose, state, questions["action"]["instructions"]))
        return picks.pop(0)

    monkeypatch.setattr(BLL_AI_Chat.AIChatManager, "_decide", decide)
    turn_of = {"chat_id": chat["id"], "encounter_id": "e1", "person_id": brenna["id"], "line_id": line["id"]}
    asked = {"combat_turn": turn_of}
    turn = server.post("/v1/ai_chat/combat_turn", json=asked, headers=headers).json()["combat_turn"]
    assert turn["acted"] is True and taken == [("attack:longsword", ["p-wren"])] and passed == ["e1"]
    purpose, state, instructions = read[0]
    assert purpose == "Combat: person's turn" and "I draw my sword and strike at it." in state
    assert "describe" in instructions
    # A line that describes none of the options leaves the turn theirs.
    again = server.post("/v1/ai_chat/combat_turn", json=asked, headers=headers).json()["combat_turn"]
    assert again == {**again, "acted": False, "reason": "the line describes no action"} and passed == ["e1"]


SIDES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "combat-cases.json").read_text())


@pytest.mark.parametrize("case", SIDES["cases"], ids=lambda case: case["name"])
def test_each_stands_by_their_own_disposition(case: dict[str, Any]) -> None:
    # The operator, 2026-11-24: "Combat sides should be based on character disposition not blanket red team
    # and blue team."
    stances, questions = combat_stances(
        case["people"], case["party"], case["chat_dispositions"], case["attitudes"], case["named"]
    )
    assert list(questions) == case["questions"]
    for question in questions.values():
        assert set(question["criteria"]) == {"friendly", "hostile", "neutral"}
    assert answered_stances(stances, case["answers"], questions, case["party"]) == case["stances"]


@pytest.mark.parametrize("case", SIDES["open_cases"], ids=lambda case: case["name"])
def test_the_vtts_open_choices_are_settled_among_its_options(case: dict[str, Any]) -> None:
    questions = open_questions(case["choices"])
    assert list(questions) == case["questions"]
    for question, choice in zip(questions.values(), case["choices"], strict=True):
        assert list(question["criteria"]) == choice["options"]
    assert settled(case["choices"], case["answers"], case["hostile_now"]) == case["calls"]


def test_a_fight_opens_with_each_ones_disposition(server: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # The operator, 2026-11-24: "Combat sides should be based on character disposition not blanket red team and
    # blue team." The VTT reads the wiki's rows itself and offers what it can't settle as open_choices.
    user = create_user(server)  # type: ignore[no-untyped-call]
    headers = {"Authorization": f"Bearer {user.jwt}"}
    world = server.post("/v1/campaign", json={"campaign": {"name": "Weir"}}, headers=headers).json()["campaign"]["id"]
    _rules_as_written(server, headers, world)
    tam = server.post(
        "/v1/person", json={"person": {"name": "Tam", "kind": "pc", "campaign_id": world}}, headers=headers
    ).json()["person"]
    made = {"chat": {"title": "Weir", "character_ids": [tam["id"]], "campaign_id": world}}
    chat = server.post("/v1/chat", json=made, headers=headers).json()["chat"]
    shout = "A bloated drowned thing heaves itself out of the millrace at me. I strike at it."
    said = {"chat_message": {"chat_id": chat["id"], "role": "user", "swipes": [shout]}}
    line = server.post("/v1/chat_message", json=said, headers=headers).json()["chat_message"]
    opened: list[dict[str, Any]] = []
    set_to: list[tuple[str, str | None, list[str] | None]] = []

    async def current_encounter(_requester: str, _campaign: str) -> None:
        return None

    async def start_encounter(
        _requester: str,
        _campaign: str,
        scene_id: str | None = None,
        person_ids: list[str] | None = None,
        dispositions: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        opened.append({"person_ids": person_ids, "dispositions": dispositions})
        return {
            "id": "e1",
            "status": "running",
            "round": 1,
            "combatants": [{"person_id": "drowned", "hostile_to": ["brenna"]}],
            "open_choices": [
                {
                    "person_id": "hesk",
                    "name": "Old Hesk",
                    "toward": "brenna",
                    "toward_name": "Brenna",
                    "reason": "no disposition recorded",
                    "options": ["friendly", "neutral", "hostile"],
                }
            ],
        }

    async def set_disposition(
        _requester: str,
        _encounter: str,
        person: str,
        disposition: str | None = None,
        hostile_to: list[str] | None = None,
    ) -> dict[str, Any]:
        set_to.append((person, disposition, hostile_to))
        return {"id": "e1", "status": "running", "round": 1, "open_choices": []}

    found = {
        "current_encounter": current_encounter,
        "start_encounter": start_encounter,
        "set_disposition": set_disposition,
    }
    found |= {"roll_initiative": start_encounter, "start_combat": start_encounter}
    monkeypatch.setattr(AbstractExtensionProvider, "loaded_ability", lambda _registry, _ext, name: found.get(name))
    rows = {
        "brenna": {"id": "brenna", "name": "Brenna", "kind": "pc"},
        "hesk": {"id": "hesk", "name": "Old Hesk", "kind": "npc"},
        "drowned": {"id": "drowned", "name": "Drowned Thing", "kind": "npc"},
    }

    async def scene(_registry: Any, _requester: str, _campaign: str | None) -> dict[str, Any]:
        return {"id": "s1"}

    async def people(_registry: Any, _requester: str, _campaign: str | None) -> list[str]:
        return list(rows)

    monkeypatch.setattr(WikiReads, "scene_now", scene)
    monkeypatch.setattr(WikiReads, "scene_people", people)
    monkeypatch.setattr(
        WikiReads, "world_entities_by_id", lambda _r, _u, ids: [rows[one] for one in ids if one in rows]
    )
    asked_of: list[tuple[str, list[str]]] = []

    async def decide(_self: Any, purpose: str, _asked: Any, _state: str, questions: dict[str, Any]) -> Any:
        asked_of.append((purpose, list(questions)))
        if "fight" in questions:
            return {"fight": {"choice": "a fight starts"}}
        if "open_0" in questions:
            return {"open_0": {"choice": "neutral"}}
        return {"disposition_drowned": {"choice": "hostile"}}

    monkeypatch.setattr(BLL_AI_Chat.AIChatManager, "_decide", decide)
    asked = {"combat_check": {"chat_id": chat["id"], "leaf_id": line["id"]}}
    answer = server.post("/v1/ai_chat/combat_check", json=asked, headers=headers).json()["combat_check"]
    assert answer["started"] is True and answer["encounter_id"] == "e1"
    # The line names the drowned thing, so it's asked; Hesk, unnamed, is the VTT's open choice, and a bystander the
    # line doesn't name stays neutral without a model call (live run, 2026-11-24: the decider set him on Tam).
    # The drowned thing is whom the line brings in to attack: hostile to the party with no question (build56).
    assert asked_of == [("Combat: start", ["fight"])]
    assert opened[0]["dispositions"] == {
        "brenna": {"disposition": "friendly", "hostile_to": []},
        "drowned": {"disposition": "hostile", "hostile_to": ["brenna"]},
    }
    assert set_to == [("hesk", "neutral", [])]


def test_the_party_never_turns_on_itself_and_bystanders_stay_out() -> None:
    # Live run, 2026-11-24: the line named only the creature attacked; Tam (the party) came out hostile to the seat.
    options = ["friendly", "neutral", "hostile"]
    choices = [
        {"person_id": "tam", "toward": "brenna", "options": options},
        {"person_id": "hesk", "toward": "tam", "options": options},
        {"person_id": "thing", "toward": "brenna", "options": options},
    ]
    preset = defaulted_choices(choices, ["brenna", "tam"], ["thing"])
    assert preset == {"open_0": {"choice": "friendly"}, "open_1": {"choice": "neutral"}}


def test_an_attitude_given_as_a_record_is_read_as_its_word() -> None:
    # build58 live run: the wiki's current attitude came as a record, and combat_check crashed.
    people = [{"id": "brenna", "name": "Brenna"}, {"id": "thing", "name": "Thing"}]
    attitudes = {"thing": {"brenna": {"attitude": "hostile", "since": "today"}, "party": {"attitude": "hostile"}}}
    stances, _questions = combat_stances(people, ["brenna"], {}, attitudes, [])
    assert stances["thing"] == {"stance": "hostile", "hostile_to": ["brenna"]}


# Build89's suite, The Red Hand Bandits: a hay cart sent "into the two bandits by the well" came back as Sera Hallowell
# attacking Dorn Ironmantle, her own party's.
def test_an_attack_on_a_friend_is_taken_only_when_the_line_names_them() -> None:
    _questions, by_action, by_target = combat_questions(OPTIONS, "Guard", "", by_line=True)
    at_bram = {"action": {"choice": "Longsword"}, "target": {"choice": "Bram"}}
    assert (
        combat_pick(at_bram, OPTIONS, by_action, by_target, "sends the cart into the two bandits by the well") is None
    )
    assert combat_pick(at_bram, OPTIONS, by_action, by_target, "turns on Bram and swings") == {
        "action_id": "attack:longsword",
        "target_ids": ["p-bram"],
    }
    # An AI-run turn (no line) never strikes a friend; an enemy is struck either way.
    assert combat_pick(at_bram, OPTIONS, by_action, by_target) is None
    at_wren = {"action": {"choice": "Longsword"}, "target": {"choice": "Wren"}}
    assert (combat_pick(at_wren, OPTIONS, by_action, by_target) or {}).get("target_ids") == ["p-wren"]


# scen202's combat-trip: "Brakka, he's all yours!" then "knocks the half-orc's mate off his feet" shoved Brakka, the
# seat's own party, and the VTT turned her on him for ten rounds.
def test_a_friend_is_never_shoved_for_being_spoken_to() -> None:
    shove = {"id": "unarmed:shove-prone", "kind": "unarmed", "name": "Shove (knock prone)", "summary": ""}
    options = {**OPTIONS, "actions": [{**shove, "needs_target": True, "targets": ["p-bram", "p-wren"]}]}
    _questions, by_action, by_target = combat_questions(options, "Guard", "", by_line=True)
    at_bram = {"action": {"choice": "Shove (knock prone)"}, "target": {"choice": "Bram"}}
    line = 'Guard (to everyone): "Bram, he\'s all yours!"\nGuard knocks the mate off his feet.'
    assert combat_pick(at_bram, options, by_action, by_target, line) is None
    # The action naming him shoves him; a foe is shoved either way.
    assert (combat_pick(at_bram, options, by_action, by_target, "Guard shoves Bram aside.") or {}).get(
        "target_ids"
    ) == ["p-bram"]
    at_wren = {"action": {"choice": "Shove (knock prone)"}, "target": {"choice": "Wren"}}
    assert (combat_pick(at_wren, options, by_action, by_target, line) or {}).get("target_ids") == ["p-wren"]


# Run100's Tavern Start, brannoc's jealous: "sees a stranger with a hand on Saffi's knee ... and punches him" was played
# as Brannoc hitting Saffi Lark, his own sweetheart, for 7.
def test_a_friend_named_only_as_an_owner_is_not_struck() -> None:
    _questions, by_action, by_target = combat_questions(OPTIONS, "Guard", "", by_line=True)
    at_bram = {"action": {"choice": "Longsword"}, "target": {"choice": "Bram"}}
    line = "sees a stranger with a hand on Bram's knee, hauls him up by the collar and punches him"
    assert combat_pick(at_bram, OPTIONS, by_action, by_target, line) is None
    # Named plainly as well, he is the one struck; an enemy named as an owner still is ("the ghoul's arm").
    assert (combat_pick(at_bram, OPTIONS, by_action, by_target, "grabs Bram's collar and punches Bram") or {}).get(
        "target_ids"
    ) == ["p-bram"]
    at_wren = {"action": {"choice": "Longsword"}, "target": {"choice": "Wren"}}
    assert (combat_pick(at_wren, OPTIONS, by_action, by_target, "slashes at Wren's arm") or {}).get("target_ids") == [
        "p-wren"
    ]


def test_a_name_that_is_itself_possessive_said_whole_names_them() -> None:
    """scen106's corin: seven Fire Bolts "at The Magistrate's Boatmen" struck no one; stripped of its possessive, the
    name's "Boatmen" tied with the magistrate, whose summary mentions his boatmen."""
    options = {
        "actions": [
            {"id": "fb", "name": "Fire Bolt", "kind": "attack", "needs_target": True, "targets": ["b", "t", "a"]}
        ],
        "targets": [
            {"person_id": "b", "name": "The Magistrate's Boatmen", "hostile": False},
            {"person_id": "t", "name": "Tobin Reddle", "hostile": True},
            {"person_id": "a", "name": "Magistrate Corwin Aldous", "hostile": False},
        ],
    }
    by_target = {"The Magistrate's Boatmen": "b", "Tobin Reddle": "t", "Magistrate Corwin Aldous": "a"}
    answers = {"action": {"choice": "Fire Bolt", "probability": 0.86}, "target": {"choice": "Tobin Reddle"}}
    about = {"a": "Magistrate of Harrowgate; his hired boatmen row seized cargo out at night.", "b": "", "t": ""}
    line = "Corin Ashvale (at The Magistrate's Boatmen) casts Fire Bolt at the nearest attacker"
    pick = combat_pick(answers, options, {"Fire Bolt": "fb"}, by_target, line, about, "Corin Ashvale")
    assert (pick or {}).get("target_ids") == ["b"]
    # The magistrate named only as their owner is still not struck.
    at_aldous = {"action": {"choice": "Fire Bolt"}, "target": {"choice": "Magistrate Corwin Aldous"}}
    owner = "casts Fire Bolt at Magistrate Corwin Aldous's boat"
    assert combat_pick(at_aldous, options, {"Fire Bolt": "fb"}, by_target, owner, about, "Corin Ashvale") is None


def test_the_line_names_its_target_by_what_the_world_says_of_them() -> None:
    # build91's suite: "strikes the ghoul" was played on the bishop; "attacks the watchman" on Ysolde for ten rounds.
    crypt = [
        {"person_id": "gnawer", "name": "a grey, long-tongued thing crouched among the bones", "hostile": True},
        {"person_id": "bishop", "name": "a tall corpse in rotted bishop's vestments", "hostile": True},
    ]
    about = {"gnawer": "The Gnawer Crypt ghoul ghoul monster", "bishop": "The Pale Bishop Specter monster"}
    assert line_target("Wren Ashfield strikes the ghoul with her mace", crypt, about, "Wren Ashfield") == "gnawer"
    tavern = [
        {"person_id": "ysolde", "name": "a composed woman in a grey hood", "hostile": True},
        {"person_id": "pell", "name": "a paunchy watch constable", "hostile": True},
    ]
    assert line_target("Fennick Quill attacks the watchman with his shortsword", tavern, {}, "Fennick Quill") == "pell"
    # Nothing singles anyone out: the decision model's choice stands.
    assert line_target("attacks with his shortsword", tavern, {}, "") is None


def test_a_place_word_or_a_half_word_names_no_one() -> None:
    # build96's Tavern Start: "punches the half-orc's mate" landed on Saffi Lark, "a half-elf fiddler who plays beside
    # the dice table", by "beside" and "half".
    lantern = [
        {"person_id": "saffi", "name": "a half-elf fiddler with ribbons in her bow", "hostile": False},
        {"person_id": "brannoc", "name": "a half-orc dockhand the size of a wardrobe", "hostile": True},
    ]
    about = {
        "saffi": "Saffi Lark A half-elf fiddler who plays beside the dice table for coppers.",
        "brannoc": "Brannoc Two-Fists A huge dockhand who starts the brawl over a crooked dice game.",
    }
    line = "Brakka Ironmantle wades into the brawl beside the others and punches the half-orc's mate in the jaw."
    assert line_target(line, lantern, about, "Brakka Ironmantle") == "brannoc"


def test_what_a_target_is_called_decides_before_what_the_world_says_of_them() -> None:
    # scen200's Tavern Start, 2026-12-14: Tobin Reddle's summary tells of the half-orc, so "the half-orc's knees" tied
    # him with the half-orc dockhand and the seat's kick was never struck.
    from zephyrex.extensions.ai_chat.CombatTurn import line_target

    tavern = [
        {"person_id": "brannoc", "name": "Brannoc Two-Fists", "hostile": True},
        {"person_id": "tobin", "name": "Tobin Reddle", "hostile": False},
    ]
    about = {
        "brannoc": "Brannoc Two-Fists the half-orc dockhand A huge dockhand who lost his wages at the dice table.",
        "tobin": "Tobin Reddle the thin dice man Runs the crooked bones game the half-orc accuses him of loading.",
    }
    called = {"brannoc": "Brannoc Two-Fists the half-orc dockhand", "tobin": "Tobin Reddle the thin dice man"}
    line = "Fennick Quill kicks a stool into the half-orc's knees and punches him hard in the gut."
    assert line_target(line, tavern, about, "Fennick Quill") is None
    assert line_target(line, tavern, about, "Fennick Quill", called) == "brannoc"
    # Nothing either is called by: what the world says still decides.
    grab = "Fennick Quill grabs the man who runs the bones game"
    assert line_target(grab, tavern, about, "Fennick Quill", called) == "tobin"


def test_an_owner_in_a_line_or_a_label_is_never_the_target() -> None:
    # scen201's Tavern Start, 2026-12-14: with Brannoc's Mates ("the half-orc's two mates") beside the half-orc
    # dockhand, "the half-orc's knees" tied the two on "half-orc" and the seat's kick landed on the mates.
    from zephyrex.extensions.ai_chat.CombatTurn import line_target

    tavern = [
        {"person_id": "brannoc", "name": "Brannoc Two-Fists", "hostile": True},
        {"person_id": "mates", "name": "Brannoc's Mates", "hostile": True},
    ]
    about = {
        "brannoc": "Brannoc Two-Fists the half-orc dockhand A huge dockhand who lost his wages at the dice table.",
        "mates": "Brannoc's Mates the half-orc's two mates Two dockhands in oilskins who drink with Brannoc.",
    }
    called = {
        "brannoc": "Brannoc Two-Fists the half-orc dockhand",
        "mates": "Brannoc's Mates the half-orc's two mates",
    }
    kick = "Fennick Quill kicks a stool into the half-orc's knees and punches him hard in the gut."
    trip = "Fennick Quill drops off the bar and knocks the half-orc's mate off his feet."
    assert line_target(kick, tavern, about, "Fennick Quill", called) == "brannoc"
    assert line_target(trip, tavern, about, "Fennick Quill", called) == "mates"


def test_a_turn_without_a_blow_is_a_fighting_kind_and_never_an_attack() -> None:
    # run105e's the-tavern-start-ysolde, 2026-12-08: an order called mid-fight matched no option, kept the turn, and the
    # fight never left round 1. A dodge or an order passes the turn; an attack or grapple that matches nothing doesn't.
    from zephyrex.extensions.ai_chat.CombatTurn import COMBAT

    without = set(COMBAT["turn_without_blow"])
    assert without <= set(COMBAT["over_fighting"])
    assert "calling orders or taunts mid-fight" in without
    assert "dodging, blocking or taking cover from an attack" in without
    assert "attacking or striking someone" not in without
    assert "grappling, shoving or tripping someone" not in without


def test_an_attack_that_fits_a_friend_and_a_foe_is_aimed_at_the_foe() -> None:
    # run105e's goblin ambush, 2026-12-08: "shoots the nearest goblin with her longbow" fitted Snikkit and Grukka, the
    # party's own goblin guide; no one was singled out, and the fight sat in round 1 for ten turns.
    _questions, by_action, by_target = combat_questions(OPTIONS, "Ilsa", "", by_line=True)
    about = {"p-bram": "Bram, a goblin guide", "p-wren": "Wren, a goblin raider"}
    unsure = {"action": {"choice": "Longsword"}, "target": {"choice": "Bram", "probability": 0.29}}
    line = "Ilsa slashes at the nearest goblin"
    assert combat_pick(unsure, OPTIONS, by_action, by_target, line, about, "Ilsa") == {
        "action_id": "attack:longsword",
        "target_ids": ["p-wren"],
    }
    # A friend named alone is still the one struck.
    assert (combat_pick(unsure, OPTIONS, by_action, by_target, "Ilsa slashes at Bram", about, "Ilsa") or {}).get(
        "target_ids"
    ) == ["p-bram"]


def test_a_line_with_its_action_and_no_target_asks_whom_foes_first() -> None:
    # run105e, 2026-12-08: Brakka's "swings her warhammer at the nearest of them", ten turns of "matches nothing".
    from zephyrex.extensions.ai_chat.CombatTurn import aim_choices

    _questions, by_action, _by_target = combat_questions(OPTIONS, "Brakka", "", by_line=True)
    assert aim_choices({"action": {"choice": "Longsword"}}, OPTIONS, by_action) == ["Wren", "Bram"]
    assert aim_choices({"action": {"choice": "hold"}}, OPTIONS, by_action) == []
    assert aim_choices(None, OPTIONS, by_action) == []


@pytest.mark.parametrize(
    ("role", "channel", "reason"),
    [
        ("system", "roll", "a roll line"),
        # scen106's seat-switch, 2026-12-09: Ysolde's own reply was "Ysolde Varrin holds.", saved in character.
        ("character", "ic", "only a hold"),
    ],
)
def test_the_vtts_own_roll_line_never_starts_a_fight(
    server: TestClient, monkeypatch: pytest.MonkeyPatch, role: str, channel: str, reason: str
) -> None:
    # run105e, 2026-12-08: "Orla Fenn holds.", left at a fight's end, was read as a new fight at 0.62.
    user = create_user(server)  # type: ignore[no-untyped-call]
    headers = {"Authorization": f"Bearer {user.jwt}"}
    world = server.post("/v1/campaign", json={"campaign": {"name": "River"}}, headers=headers).json()["campaign"]["id"]
    _rules_as_written(server, headers, world)
    orla = server.post(
        "/v1/person", json={"person": {"name": "Orla Fenn", "kind": "npc", "campaign_id": world}}, headers=headers
    ).json()["person"]
    made = {"chat": {"title": "River", "character_ids": [orla["id"]], "campaign_id": world}}
    chat = server.post("/v1/chat", json=made, headers=headers).json()["chat"]
    said = {"chat_id": chat["id"], "role": role, "channel": channel, "swipes": ["Orla Fenn holds."]}
    if role == "character":
        said["speaker_character_id"] = orla["id"]
    held = {"chat_message": said}
    line = server.post("/v1/chat_message", json=held, headers=headers).json()["chat_message"]

    async def current_encounter(_requester: str, _campaign: str) -> None:
        return None

    async def never(*_args: Any, **_fields: Any) -> dict[str, Any]:
        raise AssertionError("no fight is started from a roll line")

    found = {
        "current_encounter": current_encounter,
        "start_encounter": never,
        "roll_initiative": never,
        "start_combat": never,
    }
    monkeypatch.setattr(AbstractExtensionProvider, "loaded_ability", lambda _registry, _ext, name: found.get(name))

    async def decide(*_args: Any) -> dict[str, Any]:
        raise AssertionError("a roll line is never asked about")

    monkeypatch.setattr(BLL_AI_Chat.AIChatManager, "_decide", decide)
    asked = {"combat_check": {"chat_id": chat["id"], "leaf_id": line["id"]}}
    answer = server.post("/v1/ai_chat/combat_check", json=asked, headers=headers)
    assert answer.status_code == 200, answer.text
    assert answer.json()["combat_check"] == {**answer.json()["combat_check"], "started": False, "reason": reason}


def test_an_action_that_reaches_no_one_is_not_offered_when_reach_is_checked() -> None:
    # Zephyrex VTT ba2f55d: with a scene and tokens, each action's targets are those it reaches; a melee weapon with
    # no one adjacent, or a spell with no one in range, has none and isn't a legal choice. An action needing no
    # target stays. Unchecked (no scene or token), everything is offered as before.
    options = {
        "turn": True,
        "action_available": True,
        "reach": "checked",
        "actions": [
            {"id": "a-sword", "name": "Longsword", "kind": "attack", "needs_target": True, "targets": []},
            {"id": "a-bolt", "name": "Fire Bolt", "kind": "spell", "needs_target": True, "targets": []},
            {"id": "a-bow", "name": "Shortbow", "kind": "attack", "needs_target": True, "targets": ["p-wren"]},
            {"id": "a-dash", "name": "Dash", "kind": "other", "needs_target": False, "targets": []},
        ],
        "targets": [{"person_id": "p-wren", "name": "Wren", "hostile": True}],
    }
    _questions, by_action, _by_target = combat_questions(options, "Brakka", "")
    assert list(by_action) == ["Shortbow", "Dash"]
    _questions, by_action, _by_target = combat_questions({**options, "reach": "unchecked"}, "Brakka", "")
    assert list(by_action) == ["Longsword", "Fire Bolt", "Shortbow", "Dash"]


def test_a_melee_attack_at_someone_a_move_away_approaches_them() -> None:
    # Zephyrex VTT d0200cf: approach_targets are those a melee attack reaches by moving first (scen184's
    # jump-the-watchman: a shortsword at a watchman across the room "matched nothing" ten rounds running).
    options = {
        "turn": True,
        "action_available": True,
        "reach": "checked",
        "actions": [
            {
                "id": "a-sword",
                "name": "Shortsword",
                "kind": "attack",
                "needs_target": True,
                "targets": [],
                "approach_targets": ["p-watch"],
            },
            {"id": "a-bow", "name": "Shortbow", "kind": "attack", "needs_target": True, "targets": ["p-watch"]},
        ],
        "targets": [{"person_id": "p-watch", "name": "The Quay Watchman", "hostile": True}],
    }
    _questions, by_action, by_target = combat_questions(options, "Fennick Quill", "", by_line=True)
    assert list(by_action) == ["Shortsword", "Shortbow"]
    assert by_target == {"The Quay Watchman": "p-watch"}
    answers = {
        "action": {"choice": "Shortsword", "probability": 0.99},
        "target": {"choice": "The Quay Watchman", "probability": 0.87},
    }
    line = "Fennick Quill attacks the watchman with his shortsword."
    picked = combat_pick(answers, options, by_action, by_target, line, {}, "Fennick Quill")
    assert picked == {"action_id": "a-sword", "target_ids": ["p-watch"], "approach": True}
    bow = {**answers, "action": {"choice": "Shortbow", "probability": 0.99}}
    assert combat_pick(bow, options, by_action, by_target, line, {}, "Fennick Quill") == {
        "action_id": "a-bow",
        "target_ids": ["p-watch"],
    }


def test_a_combatant_changes_side_mid_fight_only_on_a_confident_read() -> None:
    """scen106's pell: the rivermen "hesitate", read neutral at 0.41, ended the fight with no one down."""
    named = [
        {"person_id": "r", "disposition": "hostile"},
        {"person_id": "b", "disposition": "hostile"},
        {"person_id": "y", "disposition": "neutral"},
        {"person_id": "m", "disposition": "hostile"},
    ]
    answers = {
        "disposition_r": {"choice": "neutral", "probability": 0.41},
        "disposition_b": {"choice": "neutral", "probability": 0.72},
        "disposition_y": {"choice": "neutral", "probability": 0.9},
        "disposition_m": {"choice": "allied", "probability": 0.95},
    }
    stances = ["hostile", "neutral", "friendly"]
    assert turns_taken(named, answers, stances, 0.6) == [("b", "neutral")]
    assert turns_taken(named, {"disposition_r": {"choice": "friendly"}}, stances, 0.6) == [("r", "friendly")]


def test_one_hostile_to_part_of_the_party_who_reads_hostile_turns_on_the_rest() -> None:
    """scen106's brakka: the watchman, hostile to Fennick and Maelis, levelled his blade at Brakka and stayed her
    friend."""
    named = [
        {"person_id": "w", "disposition": "hostile", "hostile_to": ["f", "m"]},
        {"person_id": "r", "disposition": "hostile", "hostile_to": ["f", "m", "b"]},
    ]
    answers = {
        "disposition_w": {"choice": "hostile", "probability": 0.8},
        "disposition_r": {"choice": "hostile", "probability": 0.8},
    }
    stances = ["hostile", "neutral", "friendly"]
    assert turns_taken(named, answers, stances, 0.6, ["f", "m", "b"]) == [("w", "hostile")]
    assert turns_taken(named, answers, stances, 0.6) == []
    assert turns_taken(named, {"disposition_w": {"choice": "hostile", "probability": 0.5}}, stances, 0.6, ["b"]) == []


def test_a_turn_strikes_when_its_actions_together_outweigh_holding() -> None:
    """scen106's silverrun: "attacks the nearest pirate", hold 0.45 against 0.55 split across six weapons, held ten
    rounds."""
    split = {
        "choice": "hold",
        "scores": {"hold": 0.45, "Flail": 0.08, "Greatsword": 0.15, "Spear": 0.12, "Javelin": 0.2},
    }
    assert action_choice({"action": split}) == "Javelin"
    calm = {"choice": "hold", "scores": {"hold": 0.6, "Flail": 0.25, "Spear": 0.15}}
    assert action_choice({"action": calm}) == "hold"
    assert action_choice({"action": {"choice": "Spear"}}) == "Spear"
    by_action = {"Longsword": "attack:longsword"}
    answers = {"action": {"choice": "hold", "scores": {"hold": 0.4, "Longsword": 0.6}}, "target": {"choice": "Wren"}}
    assert combat_pick(answers, OPTIONS, by_action, {"Wren": "p-wren"}) == {
        "action_id": "attack:longsword",
        "target_ids": ["p-wren"],
    }
