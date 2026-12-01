# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a scene reveals to the party, kept in the wiki (the operator's "learned facts" in the player's drawer;
the wiki's learn_fact, 60b18a2).

``POST /v1/ai_chat/learned`` ``{"learned": {"chat_id", "leaf_id"}}``: for each PC on the campaign's current
scene and each world entity the line names, the decision model says whether that PC now knows of it
(LearnedFacts.py; purpose "learned_facts", background work), and each yes is a knows-of record through
learn_fact. Answers ``{learned: [{person_id, target_entity_type, target_entity_id, created}]}``. The client
calls it after a line is saved, without waiting on it.
"""

from __future__ import annotations

import asyncio
from typing import Any, ClassVar

from fastapi import HTTPException
from pydantic import BaseModel as PlainModel
from pydantic import Field
from zephyrex.extensions.ai_chat.Abilities import call_ability  # type: ignore[import-not-found]
from zephyrex.lib.CustomRoute import ExposeIn, custom_route
from zephyrex.logic.AbstractLogicManager import AbstractBLLManager
from zephyrex.pydantic2.fastapi import AuthType, RouterMixin, RouteType


class LearnedRequest(PlainModel):
    chat_id: str = Field(..., min_length=1)
    leaf_id: str = Field(..., min_length=1)


class LearnedRequestEnvelope(PlainModel):
    learned: LearnedRequest


class Learned(PlainModel):
    learned: list[dict[str, Any]] = Field(default_factory=list)


class LearnedEnvelope(PlainModel):
    learned: Learned


class LearnedManager(AbstractBLLManager[Any], RouterMixin):
    """Custom routes only (an action manager)."""

    prefix: ClassVar[str | None] = "/v1/ai_chat/learned"
    tags: ClassVar[list[str] | None] = ["AI Chat"]
    auth_type: ClassVar[AuthType] = AuthType.JWT
    routes_to_register: ClassVar[list[RouteType] | None] = []

    @custom_route(
        method="POST",
        path="",
        input_model=LearnedRequestEnvelope,
        output_model=LearnedEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="What a line reveals to the PCs on the scene, kept as their known facts in the wiki (learn_fact)",
    )
    async def learned_route(self, body: LearnedRequestEnvelope) -> LearnedEnvelope:
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import (  # type: ignore[import-not-found]
            ChatManager,
            ChatMessageManager,
            shown_text,
        )

        asked = body.learned
        requester = str(self.requester.id)
        chat = ChatManager(requester_id=requester, model_registry=self.model_registry).get(id=asked.chat_id)
        line = ChatMessageManager(requester_id=requester, model_registry=self.model_registry).get(id=asked.leaf_id)
        if str(line.chat_id) != str(chat.id):
            raise HTTPException(
                status_code=422, detail={"message": "The line must be in the chat", "code": "validation_error"}
            )
        kept = await learn_from(self.model_registry, requester, chat, shown_text(line), asked)
        return LearnedEnvelope(learned=Learned(learned=kept))


async def learn_from(model_registry: Any, requester: str, chat: Any, said: str, asked: Any) -> list[dict[str, Any]]:
    """What lines reveal to the PCs on the campaign's current scene, kept as their known facts (learn_fact): the
    names said aloud of people the party knew only by sight (LearnedFacts.heard), and the places and things the
    decision model says they now know of. Run after each saved turn (the server turn) and by the route."""
    from zephyrex.extensions.AbstractExtensionProvider import loaded_ability
    from zephyrex.extensions.ai_campaign.BLL_AI_Campaign import (  # type: ignore[import-not-found]
        CampaignFrameManager,
    )
    from zephyrex.extensions.ai_chat.BLL_AI_Chat import (
        AIChatManager,
        wiki_campaign_for,
    )
    from zephyrex.extensions.ai_chat.LearnedFacts import heard, learn_questions, learned  # type: ignore[import-not-found]
    from zephyrex.extensions.ai_chat.Party import PARTY  # type: ignore[import-not-found]
    from zephyrex.extensions.ai_chat.WikiReads import (  # type: ignore[import-not-found]
        forget_turns,
        naming_for,
        scene_people,
        world_entities_by_id,
        world_entities_page,
    )

    wiki = wiki_campaign_for(
        CampaignFrameManager(requester_id=requester, model_registry=model_registry), chat.campaign_id
    )
    learn = loaded_ability(model_registry, "rpg_core", "learn_fact")
    if not wiki or learn is None:
        return []
    here = await scene_people(model_registry, requester, wiki) or []
    pcs = [
        {"id": str(row["id"]), "name": str(row.get("name") or "")}
        for row in await asyncio.to_thread(world_entities_by_id, model_registry, requester, list(here))
        # A PC is the wiki's PC tag (Party.py), or kind "pc".
        if ("pc" in (row.get("kind"), row.get("person_kind")) or PARTY["tag"] in (row.get("tags") or []))
        and row.get("name")
    ]
    entities = [
        {**row, "aliases": list(row.get("aliases") or [])}
        for row in await asyncio.to_thread(world_entities_page, model_registry, requester, wiki) or []
        if row.get("name") and not row.get("deleted") and not row.get("canon")
    ]
    facts = heard(said, pcs, await asyncio.to_thread(naming_for, model_registry, requester, wiki, entities))
    questions, about = learn_questions(said, pcs, entities)
    if questions:
        chats = AIChatManager(requester_id=requester, model_registry=model_registry)
        facts += learned(await chats._decide("learned_facts", asked, said, questions), about)
    kept: list[dict[str, Any]] = []
    for fact in facts:
        try:
            made = await call_ability(learn, model_registry, requester, text=None, learned_in=None, **fact)
        except HTTPException:
            continue
        kept.append({**fact, "created": bool(made.get("created")) if isinstance(made, dict) else False})
    if kept:
        # A name learned is read on the next build, not after the known-names cache's minute (WikiReads.READ_SECONDS).
        forget_turns()
    return kept
