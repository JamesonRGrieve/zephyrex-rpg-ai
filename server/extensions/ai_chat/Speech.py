# SPDX-License-Identifier: AGPL-3.0-or-later
"""Server voices (A29): what is sent to a model set to speak, and what is accepted back.

The lite twin is client/src/lib/speech.ts; both run contract/speech-cases.json.
"""

from __future__ import annotations

import base64
import re
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]

SPEECH: dict[str, Any] = CONTRACT["speech"]


def speech_url(base_url: str) -> str:
    """The address a server speaks at (OpenAI-compatible ``POST /audio/speech``)."""
    return re.sub(r"/(chat/)?completions$", "", base_url.rstrip("/")) + str(SPEECH["path"])


def speech_body(model: str, text: str, voice: str | None, speed: float) -> dict[str, Any]:
    """The request for a line read aloud: the contract's default voice when none is chosen."""
    return {
        "model": model,
        "input": text,
        "voice": voice or SPEECH["default_voice"],
        "speed": speed,
        "response_format": SPEECH["format"],
    }


def audio_type(content_type: str | None) -> str | None:
    """The media type of a model's answer when it is audio, without parameters; otherwise None."""
    if content_type is None:
        return None
    media = content_type.split(";", 1)[0].strip().lower()
    return media if media.startswith("audio/") else None


def audio_data_url(media_type: str, audio: bytes) -> str:
    """The audio as a data URL the browser can play."""
    return f"data:{media_type};base64,{base64.b64encode(audio).decode('ascii')}"


def voices_url(base_url: str) -> str:
    """Where a speaking server lists its voices (Speaches' ``GET /audio/voices``)."""
    return re.sub(r"/(chat/)?completions$", "", base_url.rstrip("/")) + str(SPEECH["voices_path"])


def read_voices(answer: Any) -> list[dict[str, str]]:
    """A voice list's entries ``{id, language, gender}``: ``{"voices": [...]}`` or a model entry's ``voices``."""
    rows = answer.get("voices") if isinstance(answer, dict) else answer
    out: list[dict[str, str]] = []
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and row.get("id"):
            out.append(
                {
                    "id": str(row["id"]),
                    "language": str(row.get("language") or "").lower(),
                    "gender": str(row.get("gender") or "").lower(),
                }
            )
        elif isinstance(row, str):
            out.append({"id": row, "language": "", "gender": ""})
    return out


def cast_voice(voices: list[dict[str, str]], speaker_id: str, gender: str | None) -> str | None:
    """A person's own default voice from the model's list (contract speech.$cast): in cast_languages, of their gender
    when the list has it, never the narrator's, picked by their id so it's the same every time; None with no list."""
    import hashlib

    languages = tuple(str(one).lower() for one in SPEECH["cast_languages"])
    narrator = str(SPEECH["narrator_voice"])
    usable = [one for one in voices if one["id"] != narrator and (not one["language"] or one["language"].startswith(languages))]
    wanted = {"male": "male", "man": "male", "m": "male", "female": "female", "woman": "female", "f": "female"}.get(
        str(gender or "").strip().lower()
    )
    matching = [one for one in usable if wanted is not None and one["gender"] == wanted] or usable
    if not matching:
        return None
    index = int(hashlib.sha256(speaker_id.encode()).hexdigest(), 16) % len(matching)
    return sorted(matching, key=lambda one: one["id"])[index]["id"]


def narrator_voice(voices: list[dict[str, str]]) -> str | None:
    """The narrator's voice: narrator_voice when the model lists it, else None (the model's own default)."""
    narrator = str(SPEECH["narrator_voice"])
    return narrator if any(one["id"] == narrator for one in voices) else None
