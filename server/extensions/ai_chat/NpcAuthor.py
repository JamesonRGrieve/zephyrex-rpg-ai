# SPDX-License-Identifier: AGPL-3.0-or-later
"""The figures a person's line addresses or approaches who aren't people yet (the operator, 2026-11-22):
a say line's target no person matches, and the phrase after an approach cue. Free; none means no model call.

The twin of client/src/features/chat/npcAuthor.ts, held to contract/npc-author-cases.json.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.PlayerLines import parse_player_lines  # type: ignore[import-not-found]

NPC_AUTHOR: dict[str, Any] = CONTRACT["npc_author"]
_WORD = r"[^\W\d_][\w'-]*"


def _bare(name: str) -> str:
    return re.sub(r"^(?:the|a|an)\s+", "", name.strip().lower())


def _figure(phrase: str, place: str = "") -> dict[str, str] | None:
    words = _bare(phrase).split()
    while words and words[-1] in NPC_AUTHOR["stop_words"]:
        words.pop()
    if not words:
        return None
    role = " ".join(words)
    name = "The " + " ".join(word[:1].upper() + word[1:] for word in words)
    return {"phrase": f"the {role}{place}", "name": name, "role": role}


# A creature the line brings in to fight (live run, 2026-11-24: "A bloated drowned thing heaves itself out of the
# millrace at me. I draw my sword and strike at it" authored nothing, so the fight had no foe and no target): a
# sentence that opens with "a"/"an" and up to three words, then a verb of coming at someone, in a line that attacks.
ATTACKING = re.compile(
    r"\b(attack(?:s|ed)?|strike(?:s)?(?: at)?|struck|stab(?:s|bed)?|slash(?:es|ed)?|swing(?:s)? at|swung at|"
    r"shoot(?:s)?(?: at)?|shot at|hit(?:s)?|charge(?:s|d)?|fight(?:s)?|draw(?:s)? (?:my|his|her|their) "
    r"(?:sword|blade|axe|bow|dagger|weapon)|roll(?:s)? (?:for )?initiative|lunges? at|leaps? at|springs? at|"
    r"comes? at|rush(?:es)? at|charges? at|out of the \w+ at)\b",
    re.IGNORECASE,
)
EMERGING = re.compile(
    r"(?:^|(?<=[.!?,;:])\s+|(?<=\u2014)\s*)"
    rf"(?:a|an)\s+((?:{_WORD}\s+){{0,2}}{_WORD})\s+(?:heaves|lunges|leaps|rises|bursts|"
    r"attacks|charges|crawls|drags|emerges|claws|surges|lurches|springs|drops|swoops|slithers|rushes|comes|bursts)\b",
    re.IGNORECASE,
)


def attackers(line: str, people: Sequence[Mapping[str, Any]]) -> list[str]:
    """The people a line brings in to attack ("a bloated drowned thing heaves itself out of the water at Tam"): each
    whose name, without a leading article, is the creature of an emerging phrase in a line that fights. They are
    the reason the fight starts, so they are hostile to the party without a question."""
    if not ATTACKING.search(line):
        return []
    # A saved line puts its speaker's name first ("Brenna Ashdown A bloated drowned thing heaves…", build60's live
    # run: the creature came out friendly): a person's name opening a line is taken off before the phrases are read.
    names = sorted({str(person.get("name") or "").strip() for person in people} - {""}, key=len, reverse=True)
    alternatives = "|".join(re.escape(name) for name in names)
    opener = re.compile(rf"^\s*(?:{alternatives})\b[:\s]*", re.IGNORECASE) if names else None
    lines = [opener.sub("", one) if opener is not None else one for one in line.splitlines()]
    phrases = {_bare(match.group(1).lower()) for text in lines for match in EMERGING.finditer(text)}
    found: list[str] = []
    for person in people:
        name = _bare(str(person.get("name") or ""))
        # Either ends the other at a word ("drowned thing" in "a bloated drowned thing heaves").
        same = any(name == one or one.endswith(f" {name}") or name.endswith(f" {one}") for one in phrases)
        if name and same and str(person["id"]) not in found:
            found.append(str(person["id"]))
    return found


def npc_figures(line: str, people: Sequence[Mapping[str, Any]], places: Sequence[str] = ()) -> list[dict[str, str]]:
    """The figures the line addresses or approaches who aren't people yet: {phrase, name, role}. A figure whose every
    word is in a person's name or how the party sees them is that person (the scenario suite, 2026-11-25: "the suit
    of plate" was offered as someone new beside the authored The Watchful Suit); one that is a place the world knows
    (``places``, by name) is no one (scen106's aldous: "walks up to the Leaning Lantern")."""
    present = {_bare(str(person["name"])) for person in people} | {_bare(str(place)) for place in places}
    worded = [
        set(re.findall(r"[\w']+", f"{person.get('name') or ''} {person.get('unnamed_as') or ''}".lower()))
        for person in people
    ]
    found: list[dict[str, str]] = []

    def known(role: str) -> bool:
        words = set(re.findall(r"[\w']+", role.lower()))
        return role in present or (bool(words) and any(words <= one for one in worded))

    def keep(one: dict[str, str] | None) -> None:
        if one is None or known(one["role"]) or any(other["role"] == one["role"] for other in found):
            return
        found.append(one)

    cues = "|".join(re.sub(r" ", r"\\s+", cue) for cue in sorted(NPC_AUTHOR["cues"], key=len, reverse=True))
    places = "|".join(NPC_AUTHOR["places"])
    ends = "|".join([*NPC_AUTHOR["places"], *NPC_AUTHOR["stop_words"]])
    # The noun is one or two words, never a place word or a stop word; a place after it belongs to the phrase.
    pattern = re.compile(
        rf"\b(?:{cues})\s+(?:the|a|an)\s+({_WORD}(?:\s+(?!(?:{ends})\b){_WORD})?)((?:\s+(?:{places})\s+the\s+{_WORD})?)",
        re.IGNORECASE,
    )
    for item in parse_player_lines(line, people):
        if item["kind"] == "say" and item["target_id"] is None and item["target_name"] is not None:
            keep(_figure(str(item["target_name"])))
        if item["kind"] == "say":
            continue
        for match in pattern.finditer(str(item["text"])):
            keep(_figure(match.group(1).lower(), re.sub(r"\s+", " ", match.group(2).lower())))
        if ATTACKING.search(str(item["text"])):
            for match in EMERGING.finditer(str(item["text"])):
                keep(_figure(match.group(1).lower()))
    return found


# A sentence's subject, one or two words after its article: "The barkeep looks up", "An old fisherman says".
_SUBJECT = re.compile(rf"^(?:the|a|an)\s+({_WORD})(?:\s+({_WORD}))?", re.IGNORECASE)


def speaking_figures(
    parts: Sequence[Mapping[str, Any]], at: int, people: Sequence[Mapping[str, Any]], places: Sequence[str] = ()
) -> list[dict[str, str]]:
    """Who the narration may have saying its quotation ``parts[at]`` (Reformat.prose_parts) when no one present says it
    (the operator, 2026-12-11: "Failed to make a new character and give them dialog", the narrator's barkeep "looks up
    as you enter ... 'Evening. What'll it be?'" left in the narrator's line): each sentence subject of the quotation's
    paragraph, the sentence beside it first, that isn't a person or place already known ({phrase, name, role}, as
    npc_figures gives them). A subject whose second word may be its verb ("the barkeep looks") is offered both ways; the
    decision model picks among them, never a name a model wrote."""
    quote = parts[at]
    paragraph = quote["paragraph"]
    beside = [at + 1, *range(at - 1, -1, -1)]
    known = {_bare(str(person["name"])) for person in people} | {_bare(str(place)) for place in places}
    worded = [
        set(re.findall(r"[\w']+", f"{person.get('name') or ''} {person.get('unnamed_as') or ''}".lower()))
        for person in people
    ]
    found: list[dict[str, str]] = []
    for index in beside:
        if not 0 <= index < len(parts) or parts[index]["quoted"] or parts[index]["paragraph"] != paragraph:
            continue
        subject = _SUBJECT.match(str(parts[index]["text"]).strip())
        if subject is None:
            continue
        first, second = subject.group(1), subject.group(2)
        lone = _figure(first)
        # Someone known by the first word alone ("The Barkeep raises an eyebrow") is them, whatever follows.
        if lone is not None and (
            lone["role"] in known or any(set(re.findall(r"[\w']+", lone["role"])) <= one for one in worded)
        ):
            continue
        phrases = [first] if second is None else [f"{first} {second}"]
        if second is not None and re.search(r"(?:s|ed)$", second.lower()):
            phrases = [first, f"{first} {second}"]
        for phrase in phrases:
            figure = _figure(phrase)
            if figure is None:
                continue
            words = set(re.findall(r"[\w']+", figure["role"]))
            if figure["role"] in known or any(words <= one for one in worded):
                continue
            if all(other["role"] != figure["role"] for other in found):
                found.append(figure)
    return found


# A tag that names who says the quotation after it: "The thin dice man (to Fennick Quill):", "Mags:".
_CREDIT_TAG = re.compile(r"^\s*([^():\"\u201c]{1,60}?)\s*(?:\([^)]*\))?\s*:\s*$")


def credited_speaker(
    tag: str, people: Sequence[Mapping[str, Any]]
) -> tuple[Mapping[str, Any] | None, dict[str, str] | None]:
    """Who a speech tag names (scen183, 2026-12-11: "The thin dice man (to Fennick Quill): ..." and "The barrel-armed
    landlady (to everyone): ..." were saved as the narrator's): a person of ``people`` by name, or by every word of how
    the party sees them (Mags Thornbury, "the barrel-armed landlady"), else the figure it describes ({phrase, name,
    role}) to be made someone new; (None, None) when it is no tag."""
    found = _CREDIT_TAG.match(tag)
    if found is None:
        return None, None
    phrase = found.group(1).strip()
    # Someone's voice, laugh or shout is theirs (scen199, 2026-12-14: "The watchman's voice carries down:" was made a
    # new person, "The Watchman's Voice Carries Down", who joined the fight and was killed): the owner of a possessive
    # is who says it, and the words after it are no part of who they are.
    owner = re.match(r"^(.*?[^\W\d_])['\u2019]s?\b\s+\S", phrase)
    if owner is not None:
        phrase = owner.group(1).strip()
    words = set(re.findall(r"[\w']+", _bare(phrase)))
    if not words:
        return None, None
    for person in people:
        if _bare(str(person.get("name") or "")) == _bare(phrase):
            return person, None
    for person in people:
        seen = set(re.findall(r"[\w']+", f"{person.get('name') or ''} {person.get('unnamed_as') or ''}".lower()))
        if words <= seen:
            return person, None
    # A tag that opens with how someone is named or seen and goes on to what they do is theirs (scen190, 2026-12-12:
    # "The barrel-armed landlady pauses, then adds:" was made a new person, "The Barrel-armed Landlady Pauses, Then
    # Adds", who joined the fight).
    told = _bare(phrase)
    for person in people:
        for known in (str(person.get("name") or ""), str(person.get("unnamed_as") or "")):
            if _bare(known) and re.match(rf"{re.escape(_bare(known))}\b[\s,]", told):
                return person, None
    # A description is a few words and no clause: "pauses, then adds" is no one's name.
    if "," in phrase or len(told.split()) > 4:
        return None, None
    # A name the tag gives ("Old Hesk:") is theirs as written; a description ("the thin dice man") is a figure.
    if re.match(r"^(?:the|a|an)\s", phrase, re.IGNORECASE) is None:
        # Only a name as names are written, each word capitalised ("Old Hesk", "Maud of the Weir"): "Then she says:"
        # names no one.
        joining = {"of", "the", "de", "van", "von", "du", "la"}
        if any(not (word[:1].isupper() or word in joining) for word in phrase.split()):
            return None, None
        return None, {"phrase": phrase, "name": phrase, "role": phrase.lower()}
    return None, _figure(phrase)


#: An action beat's subject: someone described, then what they do ("The half-orc blinks.", "The woman in grey leans
#: back."): the description, up to five words, before a verb in the present.
_BEAT = re.compile(r"^\s*((?:the|a|an)\s+(?:[\w'-]+\s+){0,4}?[\w'-]+)\s+(?:[a-z]+s|is|has)\b", re.IGNORECASE)
#: A beat that goes on with whoever was just described ("His fist lowers halfway.", "She pauses.").
_PRONOUN_BEAT = re.compile(r"^\s*(?:he|she|they|his|her|their|its|it)\b", re.IGNORECASE)


def beat_tag(beats: Sequence[str]) -> str | None:
    """The speech tag an action beat makes for the quotation after it, read back from the quotation through its
    paragraph's plain sentences (``beats``, nearest first): the first that describes someone doing something, past any
    that go on with a pronoun, as a tag ("The half-orc:"); None at any other sentence. "The half-orc blinks. His fist
    lowers halfway. "You... what?"" is the half-orc's (scen185, 2026-12-12, saved as the narrator's)."""
    for beat in beats:
        found = _BEAT.match(beat)
        if found is not None:
            return f"{found.group(1)}:"
        if _PRONOUN_BEAT.match(beat) is None:
            return None
    return None


def npc_writing(text: str) -> dict[str, str]:
    """The summary model's answer as the new person's fields (summary, description, personality, motive,
    voice, unnamed_as, gender), each "" where it said nothing; a plain answer is the summary."""
    start, end = text.find("{"), text.rfind("}")
    try:
        parsed = json.loads(text[start : end + 1]) if start != -1 and end > start else None
    except ValueError:
        parsed = None
    keys = ("summary", "description", "personality", "motive", "voice", "unnamed_as", "gender")
    if not isinstance(parsed, dict):
        return {key: (text.strip() if key == "summary" else "") for key in keys}
    return {key: str(parsed.get(key) or "").strip() for key in keys}


def npc_entry(fields: Mapping[str, str]) -> str:
    """The new person's wiki entry: their description, then their personality and motive as sections."""
    parts = [fields.get("description", "")]
    if fields.get("personality"):
        parts.append(f"## Personality\n\n{fields['personality']}")
    if fields.get("motive"):
        parts.append(f"## What they want\n\n{fields['motive']}")
    return "\n\n".join(part for part in parts if part)


def known_people(known: Sequence[Mapping[str, Any]]) -> str:
    """The people already in the story for the decision model: each once, by name, with how they're described before
    they're named ("Antler (a dwarf barkeep)"). "no one" when there are none."""
    seen: dict[str, str] = {}
    for person in known:
        name = str(person.get("name") or "").strip()
        if not name or name in seen:
            continue
        unnamed = str(person.get("unnamed_as") or "").strip()
        seen[name] = f"{name} ({unnamed})" if unnamed and unnamed.lower() != name.lower() else name
    return "; ".join(seen.values()) or "no one"
