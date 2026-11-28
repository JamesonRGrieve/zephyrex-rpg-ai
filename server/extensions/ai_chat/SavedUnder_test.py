# SPDX-License-Identifier: AGPL-3.0-or-later
"""Another telling of a line is saved beside it, not at the story's end (build85's suite, 2026-11-28: a story check's
rewrite of Grukka's line was saved after the newest line, so the story repeated itself and the seat's next line forked
off it)."""

from __future__ import annotations

from typing import Any

from zephyrex.extensions.ai_chat import BLL_AI_Chat  # type: ignore[import-not-found]


class _Manager:
    """What _saved_under reads: _append_under, which follows the newest line below the leaf."""

    def _append_under(self, _chat_id: Any, leaf_id: str | None) -> str | None:
        return None if leaf_id is None else f"newest below {leaf_id}"


def _asked(**fields: Any) -> Any:
    return BLL_AI_Chat.GenerateRequest(chat_id="chat", **fields)


def test_a_turn_follows_the_newest_line_below_its_leaf() -> None:
    assert BLL_AI_Chat.AIChatManager._saved_under(_Manager(), "chat", _asked(leaf_id="seat")) == "newest below seat"


def test_another_telling_goes_straight_under_the_leaf() -> None:
    asked = _asked(leaf_id="seat", beside=True)
    assert BLL_AI_Chat.AIChatManager._saved_under(_Manager(), "chat", asked) == "seat"
