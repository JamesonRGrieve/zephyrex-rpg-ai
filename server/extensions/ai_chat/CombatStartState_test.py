# SPDX-License-Identifier: AGPL-3.0-or-later
"""The fight question reads the scene, not one line (the operator, 2026-11-25: "What did it send the decision model
that it started combat?": "Garrow Blackthorn cuts in sharply." alone, chat 921f190d 07:37:41, read as a blade)."""

from __future__ import annotations

from types import SimpleNamespace

from zephyrex.extensions.ai_chat.BLL_AI_Combat import start_state  # type: ignore[import-not-found]


def _line(id_: str, parent: str | None, text: str, channel: str = "ic") -> SimpleNamespace:
    return SimpleNamespace(id=id_, parent_id=parent, channel=channel, swipes=[text], swipe_index=0)


def test_the_lines_before_it_along_its_branch_latest_last() -> None:
    rows = [
        _line("a", None, 'Thorne Ashby-Marsh (to everyone): "She had many suitors, did she?"'),
        _line("b", "a", "A human heir flinches at the question."),
        _line("q", "b", "What do I see?", channel="gm"),
        _line("c", "q", "Garrow Blackthorn cuts in sharply."),
        _line("x", "a", "A line on another branch."),
    ]
    state = start_state(rows, rows[3])
    assert state.split("\n") == [
        "Before:",
        'Thorne Ashby-Marsh (to everyone): "She had many suitors, did she?"',
        "A human heir flinches at the question.",
        "",
        "Latest line: Garrow Blackthorn cuts in sharply.",
    ]


def test_it_holds_no_more_than_its_count() -> None:
    rows = [_line(str(index), str(index - 1) if index else None, f"Line {index}.") for index in range(10)]
    assert start_state(rows, rows[-1], 3).split("\n") == ["Before:", "Line 7.", "Line 8.", "", "Latest line: Line 9."]
    assert start_state(rows[:1], rows[0]) == "Latest line: Line 0."
