# SPDX-License-Identifier: AGPL-3.0-or-later
"""AI-assisted character creation (the operator, 2026-11-23): picks only among the builder's options."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from zephyrex.extensions.ai_chat import BLL_AI_Chat  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.BuilderPick import (  # type: ignore[import-not-found]
    only_done,
    open_choices,
    pick_question,
    pick_state,
    picked_option,
)

FIGHTER = {"trait_id": "t-fighter", "name": "Fighter", "description": "A master of arms."}
WIZARD = {"trait_id": "t-wizard", "name": "Wizard", "description": "A scholar of magic."}
ELF = {"trait_id": "t-elf", "name": "Elf"}
SAGE = {"trait_id": "t-sage", "name": "Sage"}


def _step(step: int, kind: str, chosen: dict[str, str] | None, options: list[dict[str, str]]) -> dict[str, object]:
    return {"step": step, "name": kind, "choices": [{"kind": kind, "chosen": chosen, "options": options}]}


BUILDER = {
    "steps": [
        _step(2, "species", None, [ELF]),
        _step(1, "class", None, [FIGHTER, WIZARD]),
        _step(3, "ability_scores", None, [{"trait_id": "x", "name": "x"}]),
        _step(4, "background", SAGE, []),
    ]
}


def test_open_choices_come_in_step_order_without_ability_scores() -> None:
    assert [choice["kind"] for choice in open_choices(BUILDER)] == ["class", "species"]


def test_the_question_offers_only_the_options_and_reads_the_picks_so_far() -> None:
    question = pick_question(open_choices(BUILDER)[0])
    assert question["type"] == "choice" and question["criteria"] == {
        "Fighter": "A master of arms.",
        "Wizard": "A scholar of magic.",
    }
    assert pick_state("A bookish elf", []) == "The character: A bookish elf\nChosen so far: nothing yet"
    assert pick_state("x", [{"kind": "class", "name": "Wizard"}]).endswith("Chosen so far: class: Wizard")


def test_an_answer_outside_the_options_is_left_to_the_person() -> None:
    choice = open_choices(BUILDER)[0]
    assert picked_option(choice, {"choice": "Wizard"}) == WIZARD
    assert picked_option(choice, {"choice": "Necromancer"}) is None
    assert picked_option(choice, None) is None


def test_the_route_picks_in_step_order_and_leaves_what_it_cannot(monkeypatch: pytest.MonkeyPatch) -> None:
    state: dict[str, Any] = {"class": None, "species": None}

    def builder() -> dict[str, Any]:
        species = [ELF] if state["class"] else []
        return {
            "steps": [
                _step(1, "class", state["class"], [FIGHTER, WIZARD]),
                _step(2, "species", state["species"], species),
                _step(3, "ability_scores", None, [ELF]),
            ]
        }

    async def read(_requester: str, _person: str) -> dict[str, Any]:
        return builder()

    chosen: list[tuple[str, str]] = []

    async def choose(_requester: str, _person: str, kind: str, trait_id: str) -> dict[str, Any]:
        chosen.append((kind, trait_id))
        state[kind] = {"trait_id": trait_id, "name": trait_id}
        return {}

    abilities = {"builder_choices": read, "choose": choose}
    monkeypatch.setattr(BLL_AI_Chat, "loaded_ability", lambda _registry, _ext, name: abilities.get(name))

    async def decide(purpose: str, _asked: Any, _state: str, questions: dict[str, Any]) -> dict[str, Any]:
        # The class is Wizard; the species answer names nothing offered, so it's left to the person.
        return {"pick": {"choice": "Wizard" if purpose == "Builder: class" else "Dragon"}}

    manager = SimpleNamespace(requester=SimpleNamespace(id="u1"), model_registry=None, _decide=decide)
    envelope = BLL_AI_Chat.BuilderPickRequestEnvelope.model_validate(
        {"builder_pick": {"person_id": "p1", "concept": "a bookish elf"}}
    )
    result = asyncio.run(BLL_AI_Chat.AIChatManager.builder_pick_route(manager, envelope))
    assert chosen == [("class", "t-wizard")]
    assert result.builder_pick.picked == [{"kind": "class", "trait_id": "t-wizard", "name": "Wizard"}]
    assert result.builder_pick.left == ["species"]


def test_the_route_finishes_the_sheet_once_every_choice_is_picked(monkeypatch: pytest.MonkeyPatch) -> None:
    # run105e's described, 2026-12-08: choices alone left Garrow Venn with no scores, hit points or kit.
    state: dict[str, Any] = {"class": None}

    async def read(_requester: str, _person: str) -> dict[str, Any]:
        return {"steps": [_step(1, "class", state["class"], [FIGHTER, WIZARD])]}

    async def choose(_requester: str, _person: str, kind: str, trait_id: str) -> dict[str, Any]:
        state[kind] = {"trait_id": trait_id, "name": trait_id}
        return {}

    finished: list[str] = []

    async def finish(_requester: str, person: str) -> dict[str, Any]:
        finished.append(person)
        return {"pregen": {"built": True}}

    abilities = {"builder_choices": read, "choose": choose, "finish_build": finish}
    monkeypatch.setattr(BLL_AI_Chat, "loaded_ability", lambda _registry, _ext, name: abilities.get(name))

    async def decide(_purpose: str, _asked: Any, _state: str, _questions: dict[str, Any]) -> dict[str, Any]:
        return {"pick": {"choice": "Fighter"}}

    manager = SimpleNamespace(requester=SimpleNamespace(id="u1"), model_registry=None, _decide=decide)
    envelope = BLL_AI_Chat.BuilderPickRequestEnvelope.model_validate(
        {"builder_pick": {"person_id": "p1", "concept": "a loud sellsword"}}
    )
    result = asyncio.run(BLL_AI_Chat.AIChatManager.builder_pick_route(manager, envelope))
    assert result.builder_pick.left == []
    assert finished == ["p1"]


def test_the_route_picks_a_kit_and_buys_with_its_gold_and_finishes_with_them(monkeypatch: pytest.MonkeyPatch) -> None:
    """VTT 18cec37: kits and buys are offered beside the choices and stored nowhere, so each call carries them back."""
    state: dict[str, Any] = {"class": None}
    prices = {"Longsword": 15, "Shield": 10}
    calls: list[tuple[dict[str, str], list[str]]] = []

    async def read(
        _requester: str,
        _person: str,
        equipment: bool = False,
        kits: dict[str, str] | None = None,
        buy: list[str] | None = None,
    ) -> dict[str, Any]:
        kits, buy = dict(kits or {}), list(buy or [])
        calls.append((kits, buy))
        steps = [_step(1, "class", state["class"], [FIGHTER, WIZARD])]
        if equipment and state["class"]:
            options = [
                {"key": "A", "name": "Option A: Chain Mail, Greatsword"},
                {"key": "C", "name": "Option C: 155 GP"},
            ]
            chosen = next((one for one in options if one["key"] == kits.get("class")), None)
            kit = {"kind": "kit:class", "chosen": chosen, "options": options}
            steps[0]["choices"].append(kit)  # type: ignore[attr-defined]
            if kits.get("class") == "C":
                left = 155 - sum(prices[name] for name in buy)
                offered = [{"key": n, "name": f"{n} ({p} GP)"} for n, p in prices.items() if p <= left]
                done = {"key": "done", "name": "Done buying"}
                shop = {"kind": "buy", "chosen": None, "note": f"{left} GP left", "options": [*offered, done]}
                steps[0]["choices"].append(shop)  # type: ignore[attr-defined]
        return {"steps": steps}

    async def choose(_requester: str, _person: str, kind: str, trait_id: str) -> dict[str, Any]:
        state[kind] = {"trait_id": trait_id, "name": trait_id}
        return {}

    finished: list[tuple[dict[str, str], list[str]]] = []

    async def finish(
        _requester: str,
        _person: str,
        dry_run: bool = False,
        kits: dict[str, str] | None = None,
        buy: list[str] | None = None,
    ) -> dict[str, Any]:
        finished.append((dict(kits or {}), list(buy or [])))
        return {"pregen": {"built": True}}

    abilities = {"builder_choices": read, "choose": choose, "finish_build": finish}
    monkeypatch.setattr(BLL_AI_Chat, "loaded_ability", lambda _registry, _ext, name: abilities.get(name))
    asked: list[str] = []
    buys = iter(["Longsword (15 GP)", "Done buying"])

    async def decide(purpose: str, _asked: Any, _state: str, questions: dict[str, Any]) -> dict[str, Any]:
        asked.append(purpose)
        if purpose == "Builder: class":
            return {"pick": {"choice": "Fighter"}}
        if purpose == "Builder: kit:class":
            return {"pick": {"choice": "Option C: 155 GP"}}
        assert "155 GP left" in questions["pick"]["instructions"] or "140 GP left" in questions["pick"]["instructions"]
        return {"pick": {"choice": next(buys)}}

    manager = SimpleNamespace(requester=SimpleNamespace(id="u1"), model_registry=None, _decide=decide)
    envelope = BLL_AI_Chat.BuilderPickRequestEnvelope.model_validate(
        {"builder_pick": {"person_id": "p1", "concept": "a sellsword who buys his own blade"}}
    )
    result = asyncio.run(BLL_AI_Chat.AIChatManager.builder_pick_route(manager, envelope))
    assert asked == ["Builder: class", "Builder: kit:class", "Builder: buy", "Builder: buy"]
    assert [pick["kind"] for pick in result.builder_pick.picked] == ["class", "kit:class", "buy"]
    assert result.builder_pick.left == []
    assert calls[-1] == ({"class": "C"}, ["Longsword"])
    assert finished == [({"class": "C"}, ["Longsword"])]


def test_an_unanswered_kit_is_the_vtts_option_a_and_a_buy_question_reads_the_gold_left() -> None:
    buy = {"kind": "buy", "note": "140 GP left", "options": [{"key": "done", "name": "Done buying"}]}
    assert "140 GP left" in pick_question(buy)["instructions"]
    assert only_done(buy)
    kit = {"kind": "kit:class", "options": [{"key": "A", "name": "Option A: Chain Mail"}]}
    assert pick_question(kit)["criteria"] == {"Option A: Chain Mail": ""}
