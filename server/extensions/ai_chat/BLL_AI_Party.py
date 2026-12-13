# SPDX-License-Identifier: AGPL-3.0-or-later
"""The party put on the map when play starts (Zephyrex RPG's live blocker, 2026-11-23: a campaign just
started had no tokens, so presence was empty from round one).

``POST /v1/ai_chat/place_party`` ``{"place_party": {"chat_id"}}``: the seat's character, the cast's PCs, and any
cast NPC the wiki puts at the scene's place, with no token on the campaign's current scene, are put there
beside the seat (the VTT's
place_person; their wiki location follows). Answers ``{placed: [person ids], scene_id}``; without the VTT
or a scene, nothing.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any, ClassVar

from pydantic import BaseModel as PlainModel
from pydantic import Field
from zephyrex.extensions.AbstractExtensionProvider import loaded_ability
from zephyrex.extensions.ai_chat.Abilities import call_ability  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Party import PARTY  # type: ignore[import-not-found]
from zephyrex.lib.CustomRoute import ExposeIn, custom_route
from zephyrex.lib.Logging import logger
from zephyrex.logic.AbstractLogicManager import AbstractBLLManager
from zephyrex.pydantic2.fastapi import AuthType, RouterMixin, RouteType


class PlacePartyRequest(PlainModel):
    chat_id: str = Field(..., min_length=1)


class PlacePartyRequestEnvelope(PlainModel):
    place_party: PlacePartyRequest


class PartyPlaced(PlainModel):
    #: Who was put on the scene just now (those already on it aren't).
    placed: list[str] = Field(default_factory=list)
    scene_id: str | None = None


class PartyPlacedEnvelope(PlainModel):
    place_party: PartyPlaced


def party_to_place(
    cast: list[str],
    seat: str | None,
    on_scene: list[str],
    rows: Mapping[str, Mapping[str, Any]] | None = None,
    scene_location: str | None = None,
) -> list[str]:
    """The seat's character first (the others are placed beside them), then the cast's PCs, then any cast NPC the
    wiki puts at the scene's place; none already there. Presence follows where the wiki says a person is, never
    the scenario's whole cast (the operator's test-play, 2026-11-24: Orrin, the missing merchant, was given a
    token in Saltmere with the party)."""
    known = rows or {}

    def belongs(one: str) -> bool:
        if one == seat:
            return True
        row = known.get(one)
        if row is None:
            return False
        # A PC: the wiki's person_kind or kind "pc", or the PC tag (Party.py). Live run, 2026-11-24: wiki persons
        # are kind "person", so a kind check alone placed only the seat. No other cast member is placed unless the
        # wiki puts them here (the missing merchant stays missing).
        if "pc" in (row.get("kind"), row.get("person_kind")) or PARTY["tag"] in (row.get("tags") or []):
            return True
        return scene_location is not None and str(row.get("location_id") or "") == str(scene_location)

    order = [*([seat] if seat else []), *cast]
    return [
        one
        for index, one in enumerate(order)
        if one not in on_scene and one not in order[:index] and (rows is None or belongs(one))
    ]


class PlacePartyManager(AbstractBLLManager[Any], RouterMixin):
    """Custom routes only (an action manager)."""

    prefix: ClassVar[str | None] = "/v1/ai_chat/place_party"
    tags: ClassVar[list[str] | None] = ["AI Chat"]
    auth_type: ClassVar[AuthType] = AuthType.JWT
    routes_to_register: ClassVar[list[RouteType] | None] = []

    @custom_route(
        method="POST",
        path="",
        input_model=PlacePartyRequestEnvelope,
        output_model=PartyPlacedEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="The chat's party put on the campaign's current scene beside the seat (the VTT's place_person)",
    )
    async def place_party_route(self, body: PlacePartyRequestEnvelope) -> PartyPlacedEnvelope:
        from zephyrex.extensions.ai_campaign.BLL_AI_Campaign import (  # type: ignore[import-not-found]
            CampaignFrameManager,
        )
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import (  # type: ignore[import-not-found]
            ChatManager,
            wiki_campaign_for,
        )
        from zephyrex.extensions.ai_chat.BLL_AI_Session import play_context  # type: ignore[import-not-found]
        from zephyrex.extensions.ai_chat.WikiReads import (  # type: ignore[import-not-found]
            place_in_scene,
            scene_now,
            scene_people,
            world_entities_by_id,
        )

        requester = str(self.requester.id)
        chat = ChatManager(requester_id=requester, model_registry=self.model_registry).get(id=body.place_party.chat_id)
        wiki = wiki_campaign_for(
            CampaignFrameManager(requester_id=requester, model_registry=self.model_registry), chat.campaign_id
        )
        if wiki:
            # Every location's loot rolled once for the playthrough as play starts (the operator, 2026-11-29: "Each
            # location should have loot generated", the homebrew table): the VTT's roll, idempotent (a second call
            # rolls nothing new), authored loot untouched; a VTT without it, or a refusal, leaves only authored loot.
            roll = loaded_ability(self.model_registry, "rpg_dice", "roll_location_loot")
            if roll is not None:
                try:
                    await call_ability(roll, requester, wiki)
                except Exception as error:
                    logger.info(f"place_party: roll_location_loot answered {type(error).__name__}: {error}")
        scene = await scene_now(self.model_registry, requester, wiki) if wiki else None
        if scene is None:
            return PartyPlacedEnvelope(place_party=PartyPlaced())
        seat, _marks = await asyncio.to_thread(play_context, requester, self.model_registry, chat.id)
        seat_id = str(seat) if seat is not None else None
        on_scene = await scene_people(self.model_registry, requester, wiki, seat_id) or []
        cast = [str(one) for one in chat.character_ids or []]
        rows = {
            str(row["id"]): row
            for row in await asyncio.to_thread(
                world_entities_by_id, self.model_registry, requester, [*cast, *([seat] if seat else [])]
            )
        }
        placed: list[str] = []
        location = str(scene.get("location_id")) if scene.get("location_id") else None
        for person_id in party_to_place(cast, seat, on_scene, rows, location):
            near = seat if seat and seat != person_id and (seat in on_scene or seat in placed) else None
            if await place_in_scene(self.model_registry, requester, wiki, person_id, near) is not None:
                placed.append(person_id)
        return PartyPlacedEnvelope(place_party=PartyPlaced(placed=placed, scene_id=str(scene["id"])))
