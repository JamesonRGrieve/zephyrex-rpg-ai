# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a roll line did, against the case file the lite twin runs too."""

from __future__ import annotations

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.RollOutcome import roll_outcome  # type: ignore[import-not-found]

CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "roll-outcome-cases.json").read_text())


@pytest.mark.parametrize("case", CASES["cases"], ids=[case["name"] for case in CASES["cases"]])
def test_the_roll_outcome(case: dict[str, Any]) -> None:
    assert roll_outcome(case["roll"]) == case["outcome"]
