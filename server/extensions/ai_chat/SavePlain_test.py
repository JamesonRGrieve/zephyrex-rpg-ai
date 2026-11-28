# SPDX-License-Identifier: AGPL-3.0-or-later
"""A server-saved plain narration that the seat cut empties is not claimed as saved (prod, Konnor's chat ca46ae31,
2026-11-25: an empty `saved` frame told the page the turn was kept, so it neither wrote it again nor kept it, and a
whole session's narrator replies vanished)."""

from types import SimpleNamespace
from typing import Any

from zephyrex.extensions.ai_chat.BLL_AI_Chat import AIChatManager  # type: ignore[import-not-found]


class _Messages:
    def __init__(self) -> None:
        self.made: list[dict[str, Any]] = []

    def create(self, **fields: Any) -> Any:
        self.made.append(fields)
        return SimpleNamespace(id="m1")


def _owner(messages: _Messages) -> Any:
    # The turn's lines go under its leaf (no newer line below it here: BLL_AI_Chat.newest_below).
    return SimpleNamespace(
        _manager=lambda _manager: messages,
        _append_under=lambda _chat_id, leaf_id: leaf_id,
        _saved_under=lambda _chat_id, asked: asked.leaf_id,
    )


def _asked(mode: str) -> Any:
    return SimpleNamespace(mode=mode, leaf_id="leaf")


def test_a_narration_the_seat_cut_empties_is_not_claimed_saved() -> None:
    messages = _Messages()
    context = {"chat": SimpleNamespace(id="c1"), "speaker_id": None}
    got = AIChatManager._save_plain(
        _owner(messages), _asked("narrate"), context, "Fennick Quill lunges at the half-orc.", "Fennick Quill"
    )
    assert got is None
    assert messages.made == []


def test_a_narration_with_something_left_is_saved_and_said_so() -> None:
    messages = _Messages()
    context = {"chat": SimpleNamespace(id="c1"), "speaker_id": None}
    got = AIChatManager._save_plain(
        _owner(messages), _asked("narrate"), context, "The half-orc roars and swings a stool.", "Fennick Quill"
    )
    assert got is not None and got.startswith("event: saved")
    assert len(messages.made) == 1 and messages.made[0]["role"] == "narrator"
