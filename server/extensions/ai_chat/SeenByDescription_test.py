# SPDX-License-Identifier: AGPL-3.0-or-later
"""Someone the prose shows by how they look is in view (the operator's 2026-11-25 chat 921f190d: Lord Bastian's "he
grips the doorframe" credited to Seraphine Dusk), and a description opening narration starts with a capital."""

from __future__ import annotations

from zephyrex.extensions.ai_chat.Naming import seen_by_description  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Structured import run_text  # type: ignore[import-not-found]

NAMING = [
    {"id": "bastian", "name": "Lord Bastian Ashgrove", "unnamed_as": "a human heir to ashgrove manor", "known": False},
    {"id": "seraphine", "name": "Seraphine Dusk", "unnamed_as": "a human cleric", "known": True},
]
WORLD = [{"id": "bastian", "name": "Lord Bastian Ashgrove", "kind": "person", "summary": "A nervous nobleman"}]
SERAPHINE = [{"id": "seraphine", "name": "Seraphine Dusk"}]


def test_the_heir_shown_at_the_threshold_is_in_view() -> None:
    prose = "A human heir to ashgrove manor stands frozen at the threshold. His knuckles are white on the doorframe."
    seen = seen_by_description(prose, NAMING, WORLD, SERAPHINE)
    assert [one["id"] for one in seen] == ["bastian"] and seen[0]["name"] == "Lord Bastian Ashgrove"


def test_a_name_alone_brings_no_one_in() -> None:
    prose = "The letter is signed Lord Bastian Ashgrove."
    assert seen_by_description(prose, NAMING, WORLD, SERAPHINE) == []


def test_someone_already_listed_is_not_listed_twice() -> None:
    prose = "A human heir to ashgrove manor waits."
    assert seen_by_description(prose, NAMING, WORLD, [*SERAPHINE, {"id": "bastian", "name": "x"}]) == []


def test_narration_opening_on_a_description_starts_with_a_capital() -> None:
    run = {"speaker_id": None, "speaker_name": None, "lines": [{"text": "a human heir swallows hard."}]}
    assert run_text(run, []) == "A human heir swallows hard."
    quoted = {"speaker_id": None, "speaker_name": None, "lines": [{"text": "*the door creaks.*"}]}
    assert run_text(quoted, []) == "*The door creaks.*"
