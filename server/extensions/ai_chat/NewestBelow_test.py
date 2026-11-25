# SPDX-License-Identifier: AGPL-3.0-or-later
"""A turn saves under the newest line below its leaf (BLL_AI_Chat.newest_below; the operator, 2026-11-25: "putting an
action and a GM message in the same turn put each on a fork of the conversation"): a GM question sent while the
narration was written is followed, never forked beside."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from zephyrex.extensions.ai_chat.BLL_AI_Chat import newest_below  # type: ignore[import-not-found]

T0 = datetime(2026, 11, 25, 3, 0, tzinfo=UTC)


def _line(id_: str, parent: str | None, minute: int, deleted: bool = False) -> Any:
    return SimpleNamespace(
        id=id_, parent_id=parent, created_at=T0 + timedelta(minutes=minute), deleted_at=T0 if deleted else None
    )


def test_a_leaf_with_nothing_below_is_itself() -> None:
    assert newest_below([_line("action", "open", 1)], "action") == "action"


def test_a_gm_question_sent_during_the_turn_is_followed() -> None:
    lines = [_line("open", None, 0), _line("action", "open", 1), _line("gm_q", "action", 2), _line("gm_a", "gm_q", 3)]
    assert newest_below(lines, "action") == "gm_a"


def test_the_newest_of_two_children_is_followed_and_deleted_lines_are_not() -> None:
    lines = [
        _line("action", None, 1),
        _line("older", "action", 2),
        _line("newer", "action", 4),
        _line("gone", "newer", 5, deleted=True),
    ]
    assert newest_below(lines, "action") == "newer"
