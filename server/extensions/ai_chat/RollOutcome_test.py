# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a roll line did, against the case file the lite twin runs too."""

from __future__ import annotations

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.RollOutcome import (  # type: ignore[import-not-found]
    a_blow_told,
    roll_outcome,
    roll_quoted,
)

CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "roll-outcome-cases.json").read_text())


@pytest.mark.parametrize("case", CASES["cases"], ids=[case["name"] for case in CASES["cases"]])
def test_the_roll_outcome(case: dict[str, Any]) -> None:
    assert roll_outcome(case["roll"]) == case["outcome"]
    assert roll_quoted(case["roll"]) == case.get("quoted", case["roll"])


def test_a_vtt_blow_is_known_from_a_check_or_a_hold() -> None:
    # scen200 (2026-12-14): the narration under "hit, 7 damage; 0 HP left; down." was read as a new fight.
    assert a_blow_told("Brakka Ironmantle attacks Brannoc Two-Fists (rolled 20): hit, 7 damage; 0 HP left; down.")
    assert a_blow_told("Brakka Ironmantle attacks the half-orc dockhand (rolled 3): miss.")
    assert not a_blow_told("Fennick Quill: Stealth (hard). Rolled 6 (2 on the die) against 20: fails.")
    assert not a_blow_told("Tobin Reddle holds.")
    # A grapple or shove is the VTT's turn too (Zephyrex VTT 43b6e05).
    assert a_blow_told(
        "Fennick Quill uses Grapple on the half-orc dockhand: Strength save against DC 12, rolled 7: failed; "
        "the half-orc dockhand now grappled."
    )
