# SPDX-License-Identifier: AGPL-3.0-or-later
"""The GM's question tool (the operator, 2026-11-21): when the person's do line leaves its target ambiguous,
the GM asks, out of game, the options only those present. Free first, then one decide call.

The twin of client/src/features/chat/clarify.ts, held to contract/clarify-cases.json.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.ActionLines import short_names  # type: ignore[import-not-found]

CLARIFY: dict[str, Any] = CONTRACT["clarify"]


def clarify_need(
    items: Sequence[Mapping[str, Any]], seat_id: str | None, candidates: Sequence[Mapping[str, Any]]
) -> dict[str, str] | None:
    """The person's do line that may need a question: theirs, with no target, among two or more."""
    if len(candidates) < 2 or seat_id is None:
        return None
    # A line that names a thing or a place ("on the hearth", "into the fire") has its target.
    named = re.compile(
        rf"\b(?:{'|'.join(CLARIFY['object_prepositions'])})\s+(?:{'|'.join(CLARIFY['object_determiners'])})\s+[^\W\d_][\w'-]*",
        re.IGNORECASE,
    )
    # A thing the act names directly ("Investigates the paper"; the operator, 2026-11-25: asked again "despite being
    # very specific"): a non-possessive determiner and a noun. Never "his knife": a possessive is the actor's own.
    thing = re.compile(rf"\b(?:{'|'.join(CLARIFY['thing_determiners'])})\s+[^\W\d_][\w'-]*", re.IGNORECASE)
    # A person present the act names, whole or by first name ("stabs at Brakka with his dagger", scen199: asked
    # whom, among Brakka Ironmantle and the rest).
    # Only capitalised forms, matched with their case: never "the" of "the Neverborn".
    forms = {
        form.strip()
        for one in candidates
        for form in (str(one["name"]), *short_names(str(one["name"])))
        if form.strip()[:1].isupper()
    }
    alternatives = "|".join(re.escape(form) for form in sorted(forms, key=len, reverse=True))
    person = re.compile(rf"\b(?:{alternatives})\b") if forms else None
    for item in items:
        if (
            item["kind"] == "do"
            and item["speaker_id"] == seat_id
            and item["target_id"] is None
            and item.get("target_name") is None
            and not named.search(str(item["text"]))
            and not thing.search(str(item["text"]))
            and not (person is not None and person.search(str(item["text"])))
        ):
            return {"action": str(item["text"])}
    return None


def clarify_questions(action: str, actor: str, candidates: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The decide question (is it ambiguous?) and the player's question with its options."""

    def fill(text: str) -> str:
        names = ", ".join(str(one["name"]) for one in candidates)
        return text.replace("{{actor}}", actor).replace("{{action}}", action).replace("{{candidates}}", names)

    return {
        "decide": {"type": "noul", "instructions": fill(CLARIFY["ambiguous"])},
        "player": {
            "question": fill(CLARIFY["question"]),
            "options": [{"label": str(one["name"]), "value": str(one["id"])} for one in candidates],
        },
    }


def should_ask(answer: Mapping[str, Any] | None) -> bool:
    """Whether the decide answer says ask: its probability at or over the threshold."""
    return (
        isinstance(answer, Mapping)
        and isinstance(answer.get("probability"), (int, float))
        and float(answer["probability"]) >= float(CLARIFY["threshold"])
    )
