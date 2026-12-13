# SPDX-License-Identifier: AGPL-3.0-or-later
"""A server-saved plain reply is kept as written, and what the checks find is flagged on it (the operator, 2026-12-13:
nothing a model writes is dropped, cut or rewritten on its own). Before, the seat cut emptied whole narrations (prod,
Konnor's chat ca46ae31, 2026-11-25: a whole session's narrator replies vanished)."""

from types import SimpleNamespace
from typing import Any

from zephyrex.extensions.ai_chat.BLL_AI_Chat import AIChatManager  # type: ignore[import-not-found]


class _Messages:
    def __init__(self) -> None:
        self.made: list[dict[str, Any]] = []

    def create(self, **fields: Any) -> Any:
        self.made.append(fields)
        return SimpleNamespace(id="m1", flags=fields.get("flags"))


def _owner(messages: _Messages) -> Any:
    # The turn's lines go under its leaf (no newer line below it here: BLL_AI_Chat.newest_below).
    return SimpleNamespace(
        _manager=lambda _manager: messages,
        _append_under=lambda _chat_id, leaf_id: leaf_id,
        _saved_under=lambda _chat_id, asked: asked.leaf_id,
    )


def _asked(mode: str) -> Any:
    return SimpleNamespace(mode=mode, leaf_id="leaf")


def test_a_narration_that_acts_for_the_seat_is_kept_whole_and_flagged() -> None:
    messages = _Messages()
    context = {"chat": SimpleNamespace(id="c1"), "speaker_id": None}
    got = AIChatManager._save_plain(
        _owner(messages), _asked("narrate"), context, "Fennick Quill lunges at the half-orc.", "Fennick Quill"
    )
    assert got is not None and got.startswith("event: saved")
    assert messages.made[0]["swipes"] == ["Fennick Quill lunges at the half-orc."]
    assert [one["kind"] for one in messages.made[0]["flags"]] == ["seat_acted"]


def test_a_narration_with_something_left_is_saved_and_said_so() -> None:
    messages = _Messages()
    context = {"chat": SimpleNamespace(id="c1"), "speaker_id": None}
    got = AIChatManager._save_plain(
        _owner(messages), _asked("narrate"), context, "The half-orc roars and swings a stool.", "Fennick Quill"
    )
    assert got is not None and got.startswith("event: saved")
    assert len(messages.made) == 1 and messages.made[0]["role"] == "narrator"
    assert messages.made[0]["flags"] is None


def test_a_voice_reply_in_the_narrators_name_is_kept_and_flagged() -> None:
    # The build87 suite, chat 23783e70, line a215319b: a character's turn came back as narration.
    messages = _Messages()
    context = {"chat": SimpleNamespace(id="c1"), "speaker_id": "garrow"}
    got = AIChatManager._save_plain(
        _owner(messages),
        _asked("speak"),
        context,
        "Narrator: [Screen: Cogitator]\n\nSUCCESS: Turn Undead\n\n[/screen]",
        "Seraphine Dusk",
    )
    assert got is not None
    assert [one["kind"] for one in messages.made[0]["flags"]] == ["voice_narrated"]


def test_a_voice_reply_keeps_a_narrators_line_after_its_own_words_flagged() -> None:
    messages = _Messages()
    context = {"chat": SimpleNamespace(id="c1"), "speaker_id": "garrow"}
    got = AIChatManager._save_plain(
        _owner(messages),
        _asked("speak"),
        context,
        '"Hold the light steady."\nNarrator: The shadow recoils.',
        "Seraphine Dusk",
    )
    assert got is not None
    assert messages.made[0]["role"] == "character"
    assert messages.made[0]["swipes"] == ['"Hold the light steady."\nThe shadow recoils.']
    assert messages.made[0]["flags"][0]["spans"] == ["Narrator: The shadow recoils."]
