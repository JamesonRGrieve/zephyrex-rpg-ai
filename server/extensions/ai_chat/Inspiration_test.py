# SPDX-License-Identifier: AGPL-3.0-or-later
"""Inspiration for excellent in-canon roleplay (the operator, 2026-11-30): the decision model's question, a grant only
on a confident "excellent", and the lines the judge reads."""

from types import SimpleNamespace

from zephyrex.extensions.ai_chat.BLL_AI_Inspiration import (  # type: ignore[import-not-found]
    INSPIRATION,
    inspiration_question,
    inspired,
    lines_before,
)


def test_the_question_names_the_actor_and_offers_the_kinds() -> None:
    asked = inspiration_question("Wren Ashfield")
    assert "Wren Ashfield" in asked["instructions"]
    assert INSPIRATION["yes"] in asked["criteria"] and "ordinary play" in asked["criteria"]


def test_inspiration_only_on_a_confident_excellent() -> None:
    yes = str(INSPIRATION["yes"])
    assert inspired({"choice": yes, "probability": 0.91})
    assert not inspired({"choice": yes, "probability": 0.55})
    assert not inspired({"choice": "ordinary play", "probability": 0.99})
    assert not inspired(None)


def _line(id_: str, parent: str | None, channel: str = "ic", hidden: bool = False) -> SimpleNamespace:
    return SimpleNamespace(id=id_, parent_id=parent, channel=channel, hidden=hidden)


def test_the_judge_reads_the_branchs_story_lines_up_to_the_line() -> None:
    rows = [
        _line("a", None),
        _line("b", "a", channel="gm"),
        _line("c", "b"),
        _line("d", "c", hidden=True),
        _line("e", "d"),
        _line("x", "c"),  # another branch
    ]
    assert [one.id for one in lines_before(rows, "e", {"ic"}, 8)] == ["a", "c", "e"]
    assert [one.id for one in lines_before(rows, "e", {"ic"}, 2)] == ["c", "e"]
    assert [one.id for one in lines_before(rows, "x", {"ic"}, 8)] == ["a", "c", "x"]
