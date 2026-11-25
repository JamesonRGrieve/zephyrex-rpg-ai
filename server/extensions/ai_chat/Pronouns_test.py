# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pronouns from a person's own record, never guessed (the operator, 2026-11-25: "It's misgendering characters. It
thinks seraphine is male. Need pronoun enforcement.")."""

from __future__ import annotations

from zephyrex.extensions.ai_chat.Prompt import narrate_rule  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Pronouns import pronoun_rule, pronouns_of, with_pronouns  # type: ignore[import-not-found]


def test_a_gender_reads_as_pronouns_and_none_as_none() -> None:
    assert pronouns_of({"gender": "Female"}) == "she/her"
    assert pronouns_of({"gender": "male"}) == "he/him"
    assert pronouns_of({"gender": "non-binary"}) == "they/them"
    assert pronouns_of({"gender": None}) == ""
    assert pronouns_of({}) == ""


def test_the_line_carries_them_first() -> None:
    assert with_pronouns({"gender": "female"}, "Level 1 Human Cleric") == "she/her; Level 1 Human Cleric"
    assert with_pronouns({}, "Level 1 Human Cleric") == "Level 1 Human Cleric"


def test_the_narrator_is_told_seraphines_and_to_keep_to_them() -> None:
    cast = [
        {"id": "s", "name": "Seraphine Dusk", "description": "Level 1 Human Cleric", "gender": "female"},
        {"id": "g", "name": "Garrow Blackthorn", "description": "Level 1 Human Ranger", "gender": "male"},
    ]
    rule = narrate_rule({"name": "Thorne Ashby-Marsh", "description": "A wizard"}, cast)
    assert "Seraphine Dusk (she/her; Level 1 Human Cleric)" in rule
    assert "Garrow Blackthorn (he/him; Level 1 Human Ranger)" in rule
    assert pronoun_rule(cast) in rule


def test_no_pronouns_anywhere_leaves_the_rule_out() -> None:
    cast = [{"id": "s", "name": "Seraphine Dusk", "description": "Level 1 Human Cleric"}]
    assert pronoun_rule(cast) == ""
    assert "never a guessed he or she" not in narrate_rule({"name": "Thorne", "description": ""}, cast)
