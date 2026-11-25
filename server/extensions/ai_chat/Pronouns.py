# SPDX-License-Identifier: AGPL-3.0-or-later
"""A person's pronouns from their own record (the operator, 2026-11-25: "It's misgendering characters. It thinks
seraphine is male. Need pronoun enforcement."): never guessed from a name or a description."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]

PRONOUNS: dict[str, Any] = CONTRACT["pronouns"]


def pronouns_of(person: Mapping[str, Any]) -> str:
    """Their pronouns ("she/her") from their gender; "" when it's unset or not one the contract reads."""
    gender = str(person.get("gender") or "").strip().casefold()
    return str(PRONOUNS["by_gender"].get(gender, ""))


def with_pronouns(person: Mapping[str, Any], line: str) -> str:
    """Their one-line with their pronouns first: "she/her; Level 1 Human Cleric…"."""
    said = pronouns_of(person)
    return "; ".join(part for part in (said, line) if part)


def pronoun_rule(people: Sequence[Mapping[str, Any]]) -> str:
    """The rule to keep to them, when anyone has pronouns; nothing otherwise."""
    return str(PRONOUNS["rule"]) if any(pronouns_of(one) for one in people) else ""
