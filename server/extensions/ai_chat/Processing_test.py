# SPDX-License-Identifier: AGPL-3.0-or-later
"""What keeps a chat "processing" (build86's suite, 2026-11-28: label_lines, a background labelling of saved lines,
kept the Stop button and "Deciding" up for minutes after the round ended)."""

from __future__ import annotations

from types import SimpleNamespace

from zephyrex.extensions.ai_chat.BLL_AI_Chat import conversation_decisions  # type: ignore[import-not-found]


def test_a_running_decision_of_the_conversation_keeps_it_processing() -> None:
    calls = [SimpleNamespace(purpose="next_turn", status="running"), SimpleNamespace(purpose="map_step", status="done")]
    assert [call.purpose for call in conversation_decisions(calls)] == ["next_turn"]


def test_labelling_saved_lines_does_not() -> None:
    assert conversation_decisions([SimpleNamespace(purpose="label_lines", status="running")]) == []
