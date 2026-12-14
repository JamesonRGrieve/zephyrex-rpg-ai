# SPDX-License-Identifier: AGPL-3.0-or-later
"""OutputFlags against contract/output-flags-cases.json, with its twin client/src/features/chat/outputFlags.ts."""

from __future__ import annotations

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.OutputFlags import (  # type: ignore[import-not-found]
    checked_flags,
    flag,
    found,
    merged,
    with_flag,
)

CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "output-flags-cases.json").read_text())


@pytest.mark.parametrize("case", CASES["flag_cases"], ids=[case["name"] for case in CASES["flag_cases"]])
def test_a_finding_is_a_flag(case: dict[str, Any]) -> None:
    assert flag(case["kind"], case["spans"], CASES["seat"]) == case["flag"]


def test_a_kind_found_again_gains_its_spans() -> None:
    flags: Any = None
    for kind, spans in CASES["merge_case"]["steps"]:
        flags = with_flag(flags, kind, spans, CASES["seat"])
    assert flags == CASES["merge_case"]["flags"]
    assert merged(flags[:1], flags[1:], seat=CASES["seat"]) == CASES["merge_case"]["flags"]


@pytest.mark.parametrize("case", CASES["found_cases"], ids=[case["name"] for case in CASES["found_cases"]])
def test_the_checks_find_and_never_cut(case: dict[str, Any]) -> None:
    assert found(case["text"], CASES["seat"]) == case["flags"]


def test_flags_a_request_sets_are_checked() -> None:
    assert checked_flags(None) is None
    assert checked_flags([{"kind": "retold", "note": "Seen.", "spans": ["x"]}]) == [
        {"kind": "retold", "note": "Seen.", "spans": ["x"]}
    ]
    with pytest.raises(ValueError):
        checked_flags([{"kind": "made_up", "note": "x", "spans": []}])
    with pytest.raises(ValueError):
        checked_flags([{"kind": "retold", "note": " ", "spans": []}])


def test_scen203s_lines_are_flagged() -> None:
    # scen203, 2026-12-14 (twin of outputFlags.test.ts): Delia Marsh spoke a roll and its stated outcomes
    # (c5f7182a), and a line saved under the seat's name told the seat's search (5e0685e9).
    delia = (
        'Delia Marsh (to everyone): "[Roll] Fennick Quill tries to remember if he saw anyone enter or leave through the'
        " Lantern's cellar door while he was losing at bones: Recall (medium), DC 13.\""
    )
    assert "table_line" in [one["kind"] for one in found(delia, CASES["seat"]) or []]
    search = (
        "Fennick Quill completes his careful examination but finds nothing suspicious, the lockbox appears to be"
        " precisely what it seems, a simple strongbox with no additional protections."
    )
    assert "seat_acted" in [one["kind"] for one in found(search, CASES["seat"]) or []]

