# SPDX-License-Identifier: AGPL-3.0-or-later
"""A person the party doesn't know by name is shown by how they look until any PC learns it (the operator,
2026-11-25: "NPCs should have generic descriptions unless the player knows their name which gets replaced as
names are learned").

Stored lines keep the real name, so a line already saved re-labels once the name is learned; the name gives way
to its description only where it is shown: captions, and the story history the model reads, so the narrator never
sees a name the party hasn't heard. The cast is per person ``{name, unnamed_as, known}``, ``known`` already worked
out for the viewing party. Going the other way, a description the narrator writes is that person (an alias), so
what is stored names them. Pure; held to contract/naming-cases.json with features/chat/naming.ts.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_chat.ActionLines import short_names  # type: ignore[import-not-found]

_ORDINALS = ("second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth")
_ARTICLES = ("a", "an", "the")


def _nth(described: str, count: int) -> str:
    """The second and later of a shared description, told apart: "a dockhand", "a second dockhand"."""
    ordinal = _ORDINALS[count - 2] if count - 2 < len(_ORDINALS) else f"{count}th"
    article, _, rest = described.partition(" ")
    if article.lower() in _ARTICLES and rest:
        return f"{'the' if article.lower() == 'the' else 'a'} {ordinal} {rest}"
    return f"{ordinal} {described}"


def descriptions(cast: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """Each person the party knows only by sight (by lower-case name) and the description they're shown by; when
    two share one, the second and later carry an ordinal, in cast order, so the narrator and the parser can tell
    them apart ("a dockhand", "a second dockhand")."""
    out: dict[str, str] = {}
    counts: dict[str, int] = {}
    for person in cast:
        described = str(person.get("unnamed_as") or "").strip()
        name = str(person.get("name") or "").strip().lower()
        if person.get("known") or not described or not name or name in out:
            continue
        counts[described.lower()] = counts.get(described.lower(), 0) + 1
        out[name] = described if counts[described.lower()] == 1 else _nth(described, counts[described.lower()])
    return out


def caption(text: str) -> str:
    """A label as it opens a caption or sentence: its first letter upper case ("The hooded woman")."""
    return text[:1].upper() + text[1:]


def shown_name(name: str, cast: Sequence[Mapping[str, Any]]) -> str:
    """How a person is shown: their description while the party doesn't know their name, else the name. A name
    the cast doesn't hold is shown as it is."""
    return descriptions(cast).get(name.strip().lower(), name)


def _forms(name: str) -> list[str]:
    return [name, *short_names(name)]


def shown_text(text: str, cast: Sequence[Mapping[str, Any]]) -> str:
    """A text with every name the party doesn't know (whole, first or last) given as that person's description,
    capitalised where it opens a sentence, a line or a speech; a form a known person shares is left alone."""
    shown = descriptions(cast)
    names = [str(person.get("name") or "").strip() for person in cast]
    known = {form for name in names if name.lower() not in shown for form in _forms(name)}
    swaps: dict[str, str] = {}
    for name in names:
        described = shown.get(name.lower(), "")
        for form in _forms(name) if described else []:
            if form.strip() and form not in known:
                swaps.setdefault(form, described)
    if not swaps:
        return text
    pattern = re.compile(r"\b(?:" + "|".join(re.escape(one) for one in sorted(swaps, key=len, reverse=True)) + r")\b")

    def swap(match: re.Match[str]) -> str:
        before = re.sub(r"[\s\"“(*_]+$", "", text[: match.start()])
        described = swaps[match.group(0)]
        return caption(described) if before == "" or before[-1] in ".!?:\n" else described

    return pattern.sub(swap, text)


def described_people(people: Sequence[Mapping[str, Any]], cast: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """People to read a reply against, each with their description among their aliases (as written and as a
    sentence opens it), so "The hooded woman (to Quentin): ..." is stored as Delphine Halloway's line."""
    by_name = {str(one.get("name") or "").strip().lower(): one for one in cast}
    shown = descriptions(cast)
    out: list[dict[str, Any]] = []
    for person in people:
        name = str(person.get("name") or "").strip().lower()
        described = shown.get(name) or str((by_name.get(name) or {}).get("unnamed_as") or "")
        aliases = [str(one) for one in person.get("aliases") or []]
        extra = [one for one in dict.fromkeys([described.strip(), caption(described.strip())]) if one]
        out.append({**person, "aliases": list(dict.fromkeys([*aliases, *extra]))})
    return out


def seen_by_description(
    prose: str,
    cast: Sequence[Mapping[str, Any]],
    world: Sequence[Mapping[str, Any]],
    listed: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """The people the prose shows by how they look ("a human heir to ashgrove manor stands frozen at the threshold"),
    not yet among ``listed``: in view, so what they do is theirs (the operator, 2026-11-25: Lord Bastian's "he grips
    the doorframe" was credited to Seraphine Dusk). A name alone brings no one in (chat d219ba90's captain, named on a
    document)."""
    told = prose.casefold()
    have = {str(one.get("id")) for one in listed}
    by_name = {str(one.get("name") or "").strip().lower(): one for one in cast}
    found: list[dict[str, Any]] = []
    for name, described in descriptions(cast).items():
        person = by_name.get(name) or {}
        who = str(person.get("id") or "")
        if not who or who in have or described.casefold() not in told:
            continue
        entity = next((one for one in world if str(one.get("id")) == who), None)
        found.append({**(entity or {}), "id": who, "name": str(person.get("name") or "")})
        have.add(who)
    return found
