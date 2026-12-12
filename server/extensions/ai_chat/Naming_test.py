# SPDX-License-Identifier: AGPL-3.0-or-later
"""A person the party doesn't know by name is shown by their description (contract/naming-cases.json)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import PROMPT_CASES_PATH, REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.ActionLines import action_lines  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Naming import (  # type: ignore[import-not-found]
    caption,
    described_people,
    heard_names,
    hidden_names,
    shown_name,
    shown_text,
)
from zephyrex.extensions.ai_chat.Prompt import assemble_prompt  # type: ignore[import-not-found]

CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "naming-cases.json").read_text())


@pytest.mark.parametrize(("name", "shown"), CASES["shown"])
def test_a_name_the_party_does_not_know_is_its_description(name: str, shown: str) -> None:
    assert shown_name(name, CASES["cast"]) == shown


@pytest.mark.parametrize(("text", "shown"), CASES["captions"])
def test_a_caption_opens_upper_case(text: str, shown: str) -> None:
    assert caption(text) == shown


@pytest.mark.parametrize(("text", "shown"), CASES["texts"])
def test_the_story_the_model_reads_names_no_one_the_party_does_not_know(text: str, shown: str) -> None:
    assert shown_text(text, CASES["cast"]) == shown


@pytest.mark.parametrize(("text", "shown"), CASES["role_names"]["texts"])
def test_a_role_name_is_swapped_whole_and_never_inside_another_name(text: str, shown: str) -> None:
    assert shown_text(text, CASES["role_names"]["cast"]) == shown


def test_a_description_is_an_alias() -> None:
    people = described_people(CASES["people"], CASES["cast"])
    assert [person["aliases"] for person in people] == CASES["described_aliases"]


def test_a_line_the_narrator_writes_by_description_is_stored_by_name() -> None:
    people = described_people(CASES["people"], CASES["cast"])
    runs = [
        {
            "speaker_id": None,
            "speaker_name": None,
            "lines": [
                {
                    "kind": "narrate",
                    "manner": None,
                    "target_id": None,
                    "target_name": None,
                    "text": "The hooded woman sets down her cup.",
                }
            ],
        }
    ]
    out, _ = action_lines(runs, people)
    assert [(run["speaker_id"], [line["kind"] for line in run["lines"]]) for run in out] == [("del", ["do"])]


def test_the_history_read_back_names_no_one_the_party_does_not_know() -> None:
    case = CASES["prompt"]
    characters = json.loads(PROMPT_CASES_PATH.read_text(encoding="utf-8"))["characters"]
    result = assemble_prompt(
        characters=[characters[key] for key in case["characters"]],
        speaker_id=case["speaker_id"],
        persona=case["persona"],
        author_note="",
        history=case["history"],
        context_tokens=8192,
        max_tokens=400,
        naming=case["naming"],
    )
    story = [message for message in result.messages if message["role"] != "system"]
    assert story == case["history_out"]
    # The whole prompt: the cast and narrator rules, every card and lore entry.
    assert not [name for name in case["absent"] for message in result.messages if name in message["content"]]


def test_the_narrator_is_told_the_hidden_names() -> None:
    # The narrator voices everyone, so it holds the names the party hasn't learned (the operator, 2026-11-26).
    case = CASES["hidden"]
    assert hidden_names(CASES["cast"], case["template"]) == case["text"]
    assert hidden_names(case["known_cast"], case["template"]) == ""


def test_a_name_said_aloud_is_heard() -> None:
    assert heard_names('The hooded woman (to Bram Holloway): "Call me Delphine."', CASES["cast"]) == [
        "delphine halloway"
    ]
    assert heard_names("Delphine Halloway smiles.", CASES["cast"]) == []
    # A first name two people share ("Tam") names neither; a known person's name isn't news.
    assert heard_names('"Tam, over here."', CASES["cast"]) == []
    assert heard_names('"Bram, sit."', CASES["cast"]) == []


@pytest.mark.parametrize(("name", "shown"), CASES["nothing_known"]["shown"])
def test_a_name_that_is_a_description_beats_nothing_known(name: str, shown: str) -> None:
    assert shown_name(name, CASES["nothing_known"]["cast"]) == shown
