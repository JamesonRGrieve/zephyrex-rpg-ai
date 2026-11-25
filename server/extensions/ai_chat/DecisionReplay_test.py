# SPDX-License-Identifier: AGPL-3.0-or-later
"""A recorded decision is asked again with its own questions (the operator, 2026-11-25: each mismatch judged "a fault
or a fluke from LLM randomness")."""

from __future__ import annotations

from zephyrex.extensions.ai_chat.BLL_AI_Replay import replay_questions  # type: ignore[import-not-found]


def test_a_record_s_questions_are_asked_as_decide_asked_them() -> None:
    recorded = [
        {"key": "fight", "type": "choice", "instructions": "Does the latest line start a fight?", "options": None},
        {"key": "roll", "type": "choice", "instructions": "Which skill?", "options": ["Stealth", "Perception"]},
        {"type": "choice", "instructions": "no key: dropped"},
    ]
    assert replay_questions(recorded) == {
        "fight": {"type": "choice", "instructions": "Does the latest line start a fight?"},
        "roll": {"type": "choice", "instructions": "Which skill?", "criteria": ["Stealth", "Perception"]},
    }
