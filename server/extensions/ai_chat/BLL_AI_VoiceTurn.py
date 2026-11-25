# SPDX-License-Identifier: AGPL-3.0-or-later
"""A spoken turn sorted into the composer's items (the operator, 2026-11-25: "A voice input needs to be parsed and then
fed to the classification model to rewrite into actions, speech and GM").

``POST /v1/ai_chat/voice_turn`` ``{"voice_turn": {"chat_id", "text"}}``: the transcript put to the reformat model
(VoiceTurn.py) as the chat's seat: say (their words), do (what they do), ooc (to the GM); in the GM's seat, also
narrate and each item's speaker. The player's words are kept (VoiceTurn.voice_faithful). Answers
``{items: [{kind, speaker_id, target_id, text}], sorted}``: ``sorted`` false (no model, no usable answer, or one
that rewrote the words) gives the transcript back as one item to edit, a do for a character, narration for the GM.
"""

from __future__ import annotations

import asyncio
from typing import Any, ClassVar

import httpx
from pydantic import BaseModel as PlainModel
from pydantic import Field
from zephyrex.extensions.ai_chat.Reformat import REFORMAT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.VoiceTurn import (  # type: ignore[import-not-found]
    voice_faithful,
    voice_turn_items,
    voice_turn_request,
)
from zephyrex.lib.CustomRoute import ExposeIn, custom_route
from zephyrex.lib.SecretEncryption import decrypt_secret
from zephyrex.logic.AbstractLogicManager import AbstractBLLManager
from zephyrex.pydantic2.fastapi import AuthType, RouterMixin, RouteType

#: The longest transcript sorted at once (a turn, not a monologue).
VOICE_CHARACTERS = 4000


class VoiceTurnRequest(PlainModel):
    chat_id: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1, max_length=VOICE_CHARACTERS)


class VoiceTurnRequestEnvelope(PlainModel):
    voice_turn: VoiceTurnRequest


class VoiceItem(PlainModel):
    kind: str
    speaker_id: str | None = None
    target_id: str | None = None
    text: str


class VoiceTurned(PlainModel):
    items: list[VoiceItem] = Field(default_factory=list)
    sorted: bool = False


class VoiceTurnedEnvelope(PlainModel):
    voice_turn: VoiceTurned


class VoiceTurnManager(AbstractBLLManager[Any], RouterMixin):
    """Custom routes only (an action manager)."""

    prefix: ClassVar[str | None] = "/v1/ai_chat/voice_turn"
    tags: ClassVar[list[str] | None] = ["AI Chat"]
    auth_type: ClassVar[AuthType] = AuthType.JWT
    routes_to_register: ClassVar[list[RouteType] | None] = []

    @custom_route(
        method="POST",
        path="",
        input_model=VoiceTurnRequestEnvelope,
        output_model=VoiceTurnedEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="A spoken turn sorted into the composer's items (say, do, out of game; narrate in the GM's seat)",
    )
    async def voice_turn_route(self, body: VoiceTurnRequestEnvelope) -> VoiceTurnedEnvelope:
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import (  # type: ignore[import-not-found]
            AIChatManager,
            ChatManager,
        )
        from zephyrex.extensions.ai_chat.BLL_AI_Session import play_context  # type: ignore[import-not-found]
        from zephyrex.extensions.ai_chat.WikiReads import world_entities_by_id  # type: ignore[import-not-found]

        asked = body.voice_turn
        requester = str(self.requester.id)
        chat = await asyncio.to_thread(
            ChatManager(requester_id=requester, model_registry=self.model_registry).get, id=asked.chat_id
        )
        playing_id, _marks = await asyncio.to_thread(play_context, requester, self.model_registry, chat.id)
        ids = [str(one) for one in chat.character_ids or []]
        if playing_id is not None and playing_id not in ids:
            ids.append(str(playing_id))
        people = await asyncio.to_thread(world_entities_by_id, self.model_registry, requester, ids) if ids else []
        by_name = {str(one["name"]): str(one["id"]) for one in people if one.get("name")}
        seat = next((name for name, id_ in by_name.items() if id_ == playing_id), None) if playing_id else None
        gm = seat is None
        names = list(by_name)

        def unsorted() -> VoiceTurnedEnvelope:
            kind = "narrate" if gm else "do"
            return VoiceTurnedEnvelope(
                voice_turn=VoiceTurned(items=[VoiceItem(kind=kind, speaker_id=playing_id, text=asked.text.strip())])
            )

        chats = AIChatManager(requester_id=requester, model_registry=self.model_registry)
        endpoint = await asyncio.to_thread(chats._reformat_endpoint)
        if endpoint is None:
            return unsorted()
        key = decrypt_secret(endpoint.api_key) if endpoint.api_key else ""
        try:
            async with httpx.AsyncClient(timeout=float(REFORMAT["timeout_seconds"])) as client:
                answer = await client.post(
                    f"{endpoint.base_url.rstrip('/')}/chat/completions",
                    headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})},
                    json=voice_turn_request(endpoint.model, asked.text, seat, names),
                )
            content = answer.json()["choices"][0]["message"]["content"] if answer.status_code < 400 else None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            content = None
        items = voice_turn_items(content if isinstance(content, str) else None, names, gm)
        # The player's own words, re-sorted, never rewritten (VoiceTurn.voice_faithful).
        if items is None or not voice_faithful(asked.text, items):
            return unsorted()
        return VoiceTurnedEnvelope(
            voice_turn=VoiceTurned(
                sorted=True,
                items=[
                    VoiceItem(
                        kind=item["kind"],
                        speaker_id=(by_name.get(item["speaker"]) if gm else playing_id) if item["kind"] != "ooc" else None,
                        target_id=by_name.get(item["target"]) if item["target"] else None,
                        text=item["text"],
                    )
                    for item in items
                ],
            )
        )
