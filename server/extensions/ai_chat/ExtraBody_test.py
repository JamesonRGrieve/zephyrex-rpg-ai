# SPDX-License-Identifier: AGPL-3.0-or-later
"""Extra request fields per endpoint, against the case file the lite twin runs too."""

from __future__ import annotations

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.ExtraBody import extra_body_problem, with_extra_body  # type: ignore[import-not-found]

CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "extra-body-cases.json").read_text())


@pytest.mark.parametrize("case", CASES["problem_cases"], ids=[case["name"] for case in CASES["problem_cases"]])
def test_says_why_extra_fields_cant_be_kept(case: dict[str, Any]) -> None:
    assert extra_body_problem(case["value"]) == case["problem"]


@pytest.mark.parametrize("case", CASES["merge_cases"], ids=[case["name"] for case in CASES["merge_cases"]])
def test_merges_extra_fields_never_over_the_conversation(case: dict[str, Any]) -> None:
    assert with_extra_body(case["body"], case["extra"]) == case["merged"]


def test_extra_headers_are_kept_only_as_text_and_never_the_apps_own() -> None:
    # Self Hosted AI, 2026-12-07: bifrost's x-bf-passthrough-extra-params, set per endpoint.
    from zephyrex.extensions.ai_chat.ExtraBody import extra_headers_problem, with_extra_headers

    assert extra_headers_problem({"x-bf-passthrough-extra-params": "true"}) is None
    assert extra_headers_problem([]) == "Extra request headers are a JSON object"
    assert extra_headers_problem({"Authorization": "Bearer x"}) == "Extra request headers can't set Authorization"
    assert extra_headers_problem({"x-n": 1}) == "Each extra request header is a name and a text value"
    app = {"Content-Type": "application/json", "Authorization": "Bearer k"}
    merged = with_extra_headers(app, {"x-bf-passthrough-extra-params": "true", "authorization": "Bearer stolen"})
    assert merged == {"x-bf-passthrough-extra-params": "true", **app}
    assert with_extra_headers(app, None) == app
