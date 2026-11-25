# SPDX-License-Identifier: AGPL-3.0-or-later
"""A decision asked again (the operator, 2026-11-25: "I want your tests to include complete runs of each DnD scenario,
including expected decision model results for every turn. You'll compare each mismatch to determine if it is a fault
or a fluke from LLM randomness").

``POST /v1/ai_chat/decision_replay`` ``{"decision_replay": {"decision_call_id", "times"}}``: the recorded call's own
questions and state asked again of the same decision model, ``times`` times, and nothing recorded. Answers
``{replays: [answers per question], model, state_truncated}``: whether the decision holds or flips for the same
input, and whether the state was cut to the record's length (``STATE_CHARACTERS``), so a replay of a long state is
only an approximation of the original call.
"""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel as PlainModel
from pydantic import Field
from zephyrex.lib.CustomRoute import ExposeIn, custom_route
from zephyrex.lib.SecretEncryption import decrypt_secret
from zephyrex.logic.AbstractLogicManager import AbstractBLLManager
from zephyrex.pydantic2.fastapi import AuthType, RouterMixin, RouteType

#: The most replays one call may ask for.
REPLAYS_MAX = 10


class DecisionReplayRequest(PlainModel):
    decision_call_id: str = Field(..., min_length=1)
    times: int = Field(3, ge=1, le=REPLAYS_MAX)


class DecisionReplayRequestEnvelope(PlainModel):
    decision_replay: DecisionReplayRequest


class DecisionReplayed(PlainModel):
    replays: list[dict[str, Any] | None] = Field(default_factory=list)
    model: str = ""
    state_truncated: bool = False


class DecisionReplayedEnvelope(PlainModel):
    decision_replay: DecisionReplayed


def replay_questions(recorded: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """A record's questions as _decide asked them: keyed, with their options as the criteria."""
    return {
        str(one["key"]): {
            "type": one.get("type") or "choice",
            "instructions": one.get("instructions") or "",
            **({"criteria": one["options"]} if one.get("options") is not None else {}),
        }
        for one in recorded
        if one.get("key")
    }


class DecisionReplayManager(AbstractBLLManager[Any], RouterMixin):
    """Custom routes only (an action manager)."""

    prefix: ClassVar[str | None] = "/v1/ai_chat/decision_replay"
    tags: ClassVar[list[str] | None] = ["AI Chat"]
    auth_type: ClassVar[AuthType] = AuthType.JWT
    routes_to_register: ClassVar[list[RouteType] | None] = []

    @custom_route(
        method="POST",
        path="",
        input_model=DecisionReplayRequestEnvelope,
        output_model=DecisionReplayedEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="A recorded decision asked again of the same model, unrecorded: whether it holds for the same input",
    )
    async def decision_replay_route(self, body: DecisionReplayRequestEnvelope) -> DecisionReplayedEnvelope:
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import AIChatManager  # type: ignore[import-not-found]
        from zephyrex.extensions.ai_chat.BLL_AI_Review import (  # type: ignore[import-not-found]
            STATE_CHARACTERS,
            DecisionCallManager,
        )
        from zephyrex.extensions.ai_chat.Decide import ask_decider_detailed  # type: ignore[import-not-found]

        asked = body.decision_replay
        requester = str(self.requester.id)
        # The requester's own record only (the manager's access), so no one replays another's chat.
        call = DecisionCallManager(requester_id=requester, model_registry=self.model_registry).get(
            id=asked.decision_call_id
        )
        questions = replay_questions(list(call.questions or []))
        rows = AIChatManager(requester_id=requester, model_registry=self.model_registry)._deciders()
        row = next((one for one in rows if str(one.model) == str(call.model)), rows[0] if rows else None)
        if row is None or not questions:
            return DecisionReplayedEnvelope(decision_replay=DecisionReplayed(model=str(call.model)))
        replays: list[dict[str, Any] | None] = []
        for _ in range(asked.times):
            answers, _error = await ask_decider_detailed(
                row.base_url,
                row.model,
                decrypt_secret(row.api_key) if row.api_key else "",
                str(call.state or ""),
                questions,
                getattr(row, "extra_body", None),
            )
            replays.append(dict(answers) if answers is not None else None)
        return DecisionReplayedEnvelope(
            decision_replay=DecisionReplayed(
                replays=replays,
                model=str(row.model),
                state_truncated=len(str(call.state or "")) >= STATE_CHARACTERS,
            )
        )
