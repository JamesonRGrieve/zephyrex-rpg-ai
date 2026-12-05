# SPDX-License-Identifier: AGPL-3.0-or-later
"""The narrator's interludes and the free-text check, against the case file the lite twin runs too."""

from __future__ import annotations

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Prompt import forbid_text  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.VoiceGuard import (  # type: ignore[import-not-found]
    complete_text,
    meta_break,
    narrate_segments,
    paragraph_cut,
    plain_dashes,
    replay_of,
    seat_cut,
    speaks_for,
    stranger_in,
)

CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "voice-guard-cases.json").read_text())


@pytest.mark.parametrize("case", CASES["segment_cases"], ids=[case["name"] for case in CASES["segment_cases"]])
def test_a_narrations_segments(case: dict[str, Any]) -> None:
    assert narrate_segments(case["text"], case["cast"], case["seat"]) == case["segments"]


@pytest.mark.parametrize("case", CASES["speaks_cases"], ids=[case["name"] for case in CASES["speaks_cases"]])
def test_speaking_for_the_seat(case: dict[str, Any]) -> None:
    assert speaks_for(case["text"], case["refs"]) == case["hit"]


@pytest.mark.parametrize("case", CASES["stranger_cases"], ids=[case["name"] for case in CASES["stranger_cases"]])
def test_a_stranger_in_the_party(case: dict[str, Any]) -> None:
    assert stranger_in(case["text"]) == case["hit"]


@pytest.mark.parametrize("case", CASES["complete_cases"], ids=[case["name"] for case in CASES["complete_cases"]])
def test_a_complete_reply(case: dict[str, Any]) -> None:
    assert complete_text(case["text"]) == case["complete"]


@pytest.mark.parametrize("case", CASES["meta_cases"], ids=[case["name"] for case in CASES["meta_cases"]])
def test_breaking_character(case: dict[str, Any]) -> None:
    assert meta_break(case["text"]) == case["hit"]


@pytest.mark.parametrize("case", CASES["dash_cases"], ids=[case["name"] for case in CASES["dash_cases"]])
def test_no_em_dashes(case: dict[str, Any]) -> None:
    assert plain_dashes(case["text"]) == case["plain"]


@pytest.mark.parametrize("case", CASES["seat_cut_cases"], ids=[case["name"] for case in CASES["seat_cut_cases"]])
def test_acting_for_the_seat_is_cut(case: dict[str, Any]) -> None:
    assert seat_cut(case["text"], case["seat"]) == case["cut"]


@pytest.mark.parametrize("case", CASES["replay_cases"], ids=[case["name"] for case in CASES["replay_cases"]])
def test_a_replay(case: dict[str, Any]) -> None:
    assert replay_of(case["text"], case["earlier"], case.get("told", [])) == case["hit"]


@pytest.mark.parametrize("case", CASES["forbid_cases"], ids=[case["name"] for case in CASES["forbid_cases"]])
def test_a_replays_spans_are_forbidden_together(case: dict[str, Any]) -> None:
    assert forbid_text(case["forbid"]) == case["text"]


@pytest.mark.parametrize("case", CASES["runaway_cases"], ids=[case["name"] for case in CASES["runaway_cases"]])
def test_a_runaway_stops_at_a_paragraph(case: dict[str, Any]) -> None:
    assert paragraph_cut(case["text"]) == case["cut"]
