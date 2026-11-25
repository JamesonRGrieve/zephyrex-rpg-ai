# SPDX-License-Identifier: AGPL-3.0-or-later
"""A spoken turn sorted into the composer's items (contract voice_turn; the operator, 2026-11-25: "A voice input needs
to be parsed and then fed to the classification model to rewrite into actions, speech and GM"). Pure: the reformat
model's request and its answer read back; BLL_AI_VoiceTurn.py asks it."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]

VOICE_TURN: dict[str, Any] = CONTRACT["voice_turn"]


def voice_turn_schema(names: Sequence[str], gm: bool) -> dict[str, Any]:
    """Items in order: kind, speaker (the GM's turn only), target, text."""
    who: dict[str, Any] = {"type": ["string", "null"], "enum": [*dict.fromkeys(names), None]}
    kinds = list(VOICE_TURN["kinds"]) if gm else [one for one in VOICE_TURN["kinds"] if one != "narrate"]
    properties: dict[str, Any] = {"kind": {"type": "string", "enum": kinds}, "target": who, "text": {"type": "string"}}
    if gm:
        properties = {"kind": properties["kind"], "speaker": who, "target": who, "text": properties["text"]}
    return {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False},
            }
        },
        "required": ["items"],
        "additionalProperties": False,
    }


def voice_turn_request(model: str, transcript: str, seat: str | None, names: Sequence[str]) -> dict[str, Any]:
    """The reformat model's request: the seat's turn (seat named), or the GM's (seat None)."""
    gm = seat is None
    template = str(VOICE_TURN["gm_instruction" if gm else "instruction"])
    listed = ", ".join(dict.fromkeys(names)) or "no one"
    instruction = template.replace("{{seat}}", seat or "").replace("{{names}}", listed)
    return {
        "model": model,
        "messages": [{"role": "system", "content": instruction}, {"role": "user", "content": transcript.strip()}],
        "stream": False,
        "temperature": 0,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "voice_turn", "schema": voice_turn_schema(names, gm), "strict": True},
        },
    }


def voice_turn_items(content: str | None, names: Sequence[str], gm: bool) -> list[dict[str, Any]] | None:
    """The answer's items, each {kind, speaker, target, text}, names held to those offered; None when unreadable."""
    try:
        answer = json.loads(content or "")
    except ValueError:
        return None
    rows = answer.get("items") if isinstance(answer, dict) else None
    if not isinstance(rows, list):
        return None
    allowed = set(VOICE_TURN["kinds"]) if gm else set(VOICE_TURN["kinds"]) - {"narrate"}
    known = set(names)
    items: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("kind") not in allowed or not str(row.get("text") or "").strip():
            continue
        target = row.get("target") if row.get("target") in known else None
        speaker = row.get("speaker") if gm and row.get("speaker") in known else None
        items.append({"kind": row["kind"], "speaker": speaker, "target": target, "text": str(row["text"]).strip()})
    return items or None


#: Words a sorted turn may drop or change without rewriting the player: "I"/"my" turned into the verb form, the
#: "and"/"then" between items, the say/tell that becomes a say item.
_LOOSE = {"i", "i'm", "im", "i'll", "me", "my", "myself", "and", "then", "so", "say", "says", "said", "tell", "tells", "ask", "asks", "to", "that"}


def _stems(text: str) -> list[str]:
    import re

    words = [word for word in re.findall(r"[\w']+", text.lower()) if word not in _LOOSE]
    return [re.sub(r"(?:es|s|ed|ing)$", "", word) if len(word) > 4 else word for word in words]


def voice_faithful(transcript: str, items: Sequence[dict[str, Any]], kept: float = 0.8, added: float = 0.2) -> bool:
    """Whether the items are the player's words re-sorted: nearly every word kept, almost none added, by stem and
    leaving aside what turning "I open" into "opens" changes."""
    had = _stems(transcript)
    got = _stems(" ".join(str(item["text"]) for item in items))
    if not had:
        return False
    pool: dict[str, int] = {}
    for word in had:
        pool[word] = pool.get(word, 0) + 1
    hit = 0
    for word in got:
        if pool.get(word, 0) > 0:
            pool[word] -= 1
            hit += 1
    return hit / len(had) >= kept and (len(got) - hit) / len(had) <= added
