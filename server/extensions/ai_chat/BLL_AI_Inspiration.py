# SPDX-License-Identifier: AGPL-3.0-or-later
"""Inspiration for excellent in-canon roleplay (the operator, 2026-11-30: "We need a mechanic for inspiration for
excellent in-canon rp"). The rule and the state are the VTT's (rpg_dice: SRD 5.2's Heroic Inspiration, a player
character's, at most one, spent to reroll a die of their latest test; VTT 0fe0ccc); rpg-ai only judges when a seat's
line earns it, the decision model choosing among the options given, at contract decide_certainty's "inspiration".

``POST /v1/ai_chat/inspiration_check`` ``{"inspiration_check": {"chat_id", "leaf_id", "character_id"}}``: the seat's
line at ``leaf_id`` judged; on a confident "excellent", the VTT's grant_inspiration. Answers ``{granted, already,
reason, inspiration}``; where the system has no inspiration, or one is held, nothing is asked.

``POST /v1/ai_chat/spend_inspiration`` ``{"spend_inspiration": {"person_id", "test_id", "die"?}}``: the VTT's
spend_inspiration, the test as it now stands (``{test}``), its refusals (422) passed on.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any, ClassVar

from fastapi import HTTPException
from pydantic import BaseModel as PlainModel
from pydantic import Field
from zephyrex.extensions.AbstractExtensionProvider import loaded_ability
from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Abilities import call_ability  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.WikiReads import test_options, world_entities_by_id  # type: ignore[import-not-found]
from zephyrex.lib.CustomRoute import ExposeIn, custom_route
from zephyrex.logic.AbstractLogicManager import AbstractBLLManager
from zephyrex.pydantic2.fastapi import AuthType, RouterMixin, RouteType

INSPIRATION: dict[str, Any] = CONTRACT["inspiration"]


def inspiration_question(actor: str) -> dict[str, Any]:
    """The decision model's one question: whether the line is excellent in-canon roleplay (contract inspiration)."""
    return {
        "type": "choice",
        "instructions": str(INSPIRATION["question"]).replace("{{actor}}", actor),
        "criteria": dict(INSPIRATION["kinds"]),
    }


def inspired(answer: Mapping[str, Any] | None) -> bool:
    """Whether the answer earns inspiration: the excellent kind, at decide_certainty's "inspiration" or above."""
    if not isinstance(answer, Mapping) or answer.get("choice") != INSPIRATION["yes"]:
        return False
    probability = answer.get("probability")
    sure = float(CONTRACT["decide_certainty"]["inspiration"])
    return not isinstance(probability, (int, float)) or float(probability) >= sure


def lines_before(rows: list[Any], leaf_id: str, story: set[str], limit: int) -> list[Any]:
    """The branch's story lines up to and including ``leaf_id``, oldest first, the last ``limit`` of them."""
    by_id = {str(row.id): row for row in rows}
    found: list[Any] = []
    at = by_id.get(str(leaf_id))
    while at is not None:
        if getattr(at, "channel", None) in story and not getattr(at, "hidden", False):
            found.append(at)
        at = by_id.get(str(at.parent_id)) if at.parent_id else None
    return list(reversed(found))[-limit:]


class InspirationCheckRequest(PlainModel):
    chat_id: str = Field(..., min_length=1)
    #: The seat's line to judge.
    leaf_id: str = Field(..., min_length=1)
    #: Whose line it is (the seat's character).
    character_id: str = Field(..., min_length=1)


class InspirationCheckRequestEnvelope(PlainModel):
    inspiration_check: InspirationCheckRequest


class InspirationCheck(PlainModel):
    granted: bool = False
    #: One was held already (the VTT's grant gives nothing more).
    already: bool = False
    reason: str | None = None
    #: The VTT's inspiration state after ({name, held, max, reason, can_spend, rule, cite}), or None.
    inspiration: dict[str, Any] | None = None


class InspirationCheckEnvelope(PlainModel):
    inspiration_check: InspirationCheck


class InspirationCheckManager(AbstractBLLManager[Any], RouterMixin):
    """Custom routes only (an action manager)."""

    prefix: ClassVar[str | None] = "/v1/ai_chat/inspiration_check"
    tags: ClassVar[list[str] | None] = ["AI Chat"]
    auth_type: ClassVar[AuthType] = AuthType.JWT
    routes_to_register: ClassVar[list[RouteType] | None] = []

    @custom_route(
        method="POST",
        path="",
        input_model=InspirationCheckRequestEnvelope,
        output_model=InspirationCheckEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Inspiration for a seat's excellent in-canon roleplay: the decision model judges, the VTT grants",
    )
    async def inspiration_check_route(self, body: InspirationCheckRequestEnvelope) -> InspirationCheckEnvelope:
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import (  # type: ignore[import-not-found]
            PROMPT,
            AIChatManager,
            ChatManager,
            ChatMessageManager,
            shown_text,
        )

        asked = body.inspiration_check
        requester = str(self.requester.id)

        def answer(reason: str | None, **fields: Any) -> InspirationCheckEnvelope:
            return InspirationCheckEnvelope(inspiration_check=InspirationCheck(reason=reason, **fields))

        grant = loaded_ability(self.model_registry, "rpg_dice", "grant_inspiration")
        if grant is None:
            return answer("no inspiration here")
        chat = ChatManager(requester_id=requester, model_registry=self.model_registry).get(id=asked.chat_id)
        options = await test_options(self.model_registry, requester, asked.character_id)
        state = (options or {}).get("inspiration")
        if not isinstance(state, Mapping):
            return answer("the system has no inspiration")
        if state.get("held"):
            return answer("already held", already=True, inspiration=dict(state))
        rows = await asyncio.to_thread(
            ChatMessageManager(requester_id=requester, model_registry=self.model_registry).list, chat_id=chat.id
        )
        story = lines_before(rows, asked.leaf_id, set(PROMPT["story_channels"]), int(INSPIRATION["lines"]))
        line = story[-1] if story else None
        if line is None or str(line.id) != asked.leaf_id or str(line.speaker_character_id or "") != asked.character_id:
            return answer("not the character's line")
        found = await asyncio.to_thread(world_entities_by_id, self.model_registry, requester, [asked.character_id])
        people: list[Mapping[str, Any]] = list(found or [])
        actor = str((people[0] if people else {}).get("name") or "The character")
        said = shown_text(line)
        context = "\n".join(shown_text(one) for one in story[:-1])
        decision = f"{context}\n\n{actor}'s line, the one to judge:\n{said}".strip()
        chats = AIChatManager(requester_id=requester, model_registry=self.model_registry)
        answers = await chats._decide("inspiration", asked, decision, {"inspiration": inspiration_question(actor)})
        if not inspired((answers or {}).get("inspiration")):
            return answer("ordinary play")
        result = await call_ability(grant, requester, asked.character_id, reason=f"{actor}: {said[:200]}")
        if not isinstance(result, Mapping):
            return answer("the VTT gave nothing")
        held = result.get("inspiration")
        return answer(
            None,
            granted=bool(result.get("granted")),
            already=bool(result.get("already")),
            inspiration=dict(held) if isinstance(held, Mapping) else None,
        )


class SpendInspirationRequest(PlainModel):
    person_id: str = Field(..., min_length=1)
    #: The character's latest test (a test result's test_id).
    test_id: str = Field(..., min_length=1)
    #: Which die to reroll (an index into the test's rolls); the kept die by default.
    die: int | None = None


class SpendInspirationRequestEnvelope(PlainModel):
    spend_inspiration: SpendInspirationRequest


class InspirationSpent(PlainModel):
    #: The test as it now stands (the VTT's test result, with rerolled {die, was, now, rule} and the inspiration left).
    test: dict[str, Any] = Field(default_factory=dict)


class InspirationSpentEnvelope(PlainModel):
    spend_inspiration: InspirationSpent


class SpendInspirationManager(AbstractBLLManager[Any], RouterMixin):
    """Custom routes only (an action manager)."""

    prefix: ClassVar[str | None] = "/v1/ai_chat/spend_inspiration"
    tags: ClassVar[list[str] | None] = ["AI Chat"]
    auth_type: ClassVar[AuthType] = AuthType.JWT
    routes_to_register: ClassVar[list[RouteType] | None] = []

    @custom_route(
        method="POST",
        path="",
        input_model=SpendInspirationRequestEnvelope,
        output_model=InspirationSpentEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Inspiration spent on a character's latest test: the VTT rerolls the die, and the new roll stands",
    )
    async def spend_inspiration_route(self, body: SpendInspirationRequestEnvelope) -> InspirationSpentEnvelope:
        asked = body.spend_inspiration
        spend = loaded_ability(self.model_registry, "rpg_dice", "spend_inspiration")
        if spend is None:
            raise HTTPException(status_code=422, detail={"message": "No inspiration here", "code": "no_inspiration"})
        result = await call_ability(spend, str(self.requester.id), asked.person_id, asked.test_id, die=asked.die)
        return InspirationSpentEnvelope(
            spend_inspiration=InspirationSpent(test=dict(result) if isinstance(result, Mapping) else {})
        )
