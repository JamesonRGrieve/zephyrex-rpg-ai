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

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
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
        # The wiki's "a stranger" says nothing: a name that is itself a description ("The Barkeep") is shown as
        # itself (the operator's Missing Merchant, 2026-12-11: both the barkeep and a stranger read as "a stranger").
        if described.lower() == CONTRACT["naming"]["nothing_known"] and name.split(" ")[0] in _ARTICLES:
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


# The next word capitalised: what precedes it is part of a longer name.
_CAPITALISED_NEXT = re.compile(r"[ \t]+[A-Z\u00c0-\u00de]")

# Speech in quotes: what is said aloud, heard by whoever is there.
_SPOKEN = re.compile(r'"[^"\n]*"|\u201c[^\u201d\n]*\u201d')


def _spoken(text: str) -> list[tuple[int, int]]:
    return [(match.start(), match.end()) for match in _SPOKEN.finditer(text)]


def _describes(words: str, described: str) -> bool:
    """Whether ``words`` already tell a description's telling word ("dockhand", "half-orc": five letters or more)."""
    told = {word for word in re.findall(r"[\w'-]+", words.lower())}
    return any(word in told for word in re.findall(r"[\w'-]+", described.lower()) if len(word) >= 5)


def shown_text(text: str, cast: Sequence[Mapping[str, Any]]) -> str:
    """A text with every name the party doesn't know (whole, first or last) given as that person's description,
    capitalised where it opens a sentence, a line or a speech; a form a known person shares is left alone. A name
    said aloud (inside quotes) stays: it was heard (the operator, 2026-11-26: name discovery)."""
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
    alternatives = "|".join(re.escape(one) for one in sorted(swaps, key=len, reverse=True))
    pattern = re.compile(r"(, )?\b(" + alternatives + r")\b(,)?")
    spoken = _spoken(text)

    whole = {name for name in names if name}

    def swap(match: re.Match[str]) -> str:
        found = match.group(2)
        lead, trail = match.group(1) or "", match.group(3) or ""
        at = match.start(2)
        if any(start < at < end for start, end in spoken):
            return match.group(0)
        # A first or last name followed by a capitalised word is part of another name ("Split" of the barkeep called
        # Split Antler Barkeep, in "The Split Antler"): left as it is.
        if found not in whole and _CAPITALISED_NEXT.match(text, match.end(2)):
            return match.group(0)
        described = swaps[found]
        # A name set beside a description of them ("The half-orc dockhand, Brannoc, wipes...") goes, not doubled
        # (build96's Tavern Start: "The half-orc dockhand, a half-orc dockhand the size of a wardrobe, is still...").
        if lead and trail and _describes(text[max(0, match.start() - 40) : match.start()], described):
            return ""
        before = re.sub(r"[\s\"“(*_]+$", "", text[:at])
        # After a possessive the owner already says whose, so the description's article goes (scen183's
        # jump-the-watchman, 2026-12-11: "Ysolde Varrin's Rivermen" was shown as "Ysolde Varrin's the wet-cloaked
        # rivermen").
        if re.search(r"['\u2019]s$", before) and text[len(before) : at].strip() == "":
            return lead + re.sub(r"^(?:the|a|an)\s+", "", described, flags=re.IGNORECASE) + trail
        return lead + (caption(described) if before == "" or before[-1] in ".!?:\n" else described) + trail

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


def heard_names(text: str, cast: Sequence[Mapping[str, Any]]) -> list[str]:
    """The people (lower-case names) the party doesn't know whose name the text says aloud, inside quotes: an
    introduction, or someone calling them by it. A form two people share names neither."""
    shown = descriptions(cast)
    owners: dict[str, set[str]] = {}
    for person in cast:
        name = str(person.get("name") or "").strip()
        for form in _forms(name) if name else []:
            if form.strip():
                owners.setdefault(form, set()).add(name.lower())
    spoken = " ".join(text[start:end] for start, end in _spoken(text))
    heard: list[str] = []
    for form, names in sorted(owners.items(), key=lambda pair: -len(pair[0])):
        if len(names) != 1 or not re.search(r"\b" + re.escape(form) + r"\b", spoken):
            continue
        name = next(iter(names))
        if name in shown and name not in heard:
            heard.append(name)
    return heard


def hidden_names(cast: Sequence[Mapping[str, Any]], template: str) -> str:
    """For the narrator, who voices everyone: each person the party knows only by sight, as shown and by name, so
    one can give their name in speech; the template says how ({{people}}: one "- description: name" a line).
    Empty when the party knows everyone."""
    shown = descriptions(cast)
    by_name = {str(one.get("name") or "").strip().lower(): str(one.get("name") or "").strip() for one in cast}
    pairs = [(caption(described), by_name.get(name, name)) for name, described in shown.items()]
    if not pairs:
        return ""
    # The first one shown, for the template's worked example (contract naming.$hidden_scen200).
    seen, named = pairs[0]
    return (
        template.replace("{{people}}", "\n".join(f"- {one}: {name}" for one, name in pairs))
        .replace("{{example_shown}}", seen[:1].lower() + seen[1:])
        .replace("{{example_name}}", named)
    )
