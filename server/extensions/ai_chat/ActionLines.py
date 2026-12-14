# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every action of a present person is an action line, in present tense, with them as its subject: by
construction, never left to a model (the operator, 2026-11-24: "HOW THE FUCK ARE WE STILL NOT TAGGING
ACTIONS? She rose from her seat without proper tense/phrasing and without an action block.").

After the formatter: a narration sentence whose subject is a present person (by name, or a subject pronoun
meaning the nearest one named before it) becomes that person's action line; an action line's own subject
is taken off (the stored form puts the actor's name first) and its first verb put in the present. A sentence
opening on a present person's possessive ("Delphine Halloway's spine stiffens", "Her gaze sweeps across the
room") is their action too, kept as ``'s spine stiffens`` (stored ``Delphine Halloway's spine stiffens``):
build60's live run, 2026-11-24, "she set down her cup and it wasn't action tagged". A pronoun means the
nearest person named whose own pronoun doesn't say otherwise. Held to contract/action-cases.json.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.PlayerLines import bare_speech, parse_player_lines  # type: ignore[import-not-found]

ACTIONS: dict[str, Any] = CONTRACT["action_lines"]
# A sentence ends at . ! or ?, or one with a closing quote after it, before the next one opens.
_BOUNDARY = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][\"”]))\s+(?=[\"“(A-Z])")
_QUOTED = re.compile(r"[\"“]([^\"”]*)[\"”]?")
_VOWELS = "aeiou"
# A screen block (`[screen: Title]` ... `[/screen]`) is shown as written, a line of it each (build60's live run,
# 2026-11-24, chat d219ba90: the Watch Report's lines split into sentences and joined into one paragraph).
_SCREEN_OPEN = re.compile(r"\[screen(?::[^\]\n]*)?\]", re.IGNORECASE)
_SCREEN_CLOSE = re.compile(r"\[/screen\]", re.IGNORECASE)


def _open_quote(text: str) -> bool:
    """Whether a text leaves a quote open: an odd count of straight quotes, or more opening curly ones."""
    return text.count('"') % 2 == 1 or text.count("“") > text.count("”")


def quotes_whole(runs: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The runs with a quote the formatter cut across lines made whole again: a line that leaves a quote open takes
    in the lines after it up to the one that closes it (the operator, 2026-11-25, chat d219ba90: "Quotes in this
    last turn are all mangled": Inspector Mira Kettle's "...what our Mrs. Halloway here" | "does know. ...?\""
    saved as her line and a narrator's)."""
    out: list[dict[str, Any]] = []
    held: dict[str, Any] | None = None
    for run in runs:
        kept: list[dict[str, Any]] = []
        for line in run.get("lines") or []:
            text = str(line.get("text") or "").strip()
            # A say line's own quotes are taken off once ("\"The watch report says...\"\"", chat d219ba90 05:33):
            # they never leave a quote open.
            if line.get("kind") == "say":
                text = bare_speech(text)
                line = {**line, "text": text}
            if held is not None:
                # A say line is quoted already: with no quote of its own, it ends the open one (Bram Holloway's
                # "Silas Marr? His" | partner | "?", chat d219ba90 05:26).
                closes = line.get("kind") == "say" and not re.search(r"[\"“”]", text)
                joined = text + ('"' if closes else "")
                gap = "" if re.match(r"[?.!,;:…\"”]", joined) else " "
                held["text"] = f"{held['text']}{gap}{joined}".strip()
                if closes or _open_quote(text):
                    held = None
                continue
            kept.append(dict(line))
            if _open_quote(text):
                held = kept[-1]
        if kept:
            out.append({**run, "lines": kept})
    return out


def _acts(rest: str) -> bool:
    """Whether what follows a name in a say text is that person acting, a third-person verb ("clutches her hands",
    "trails off"; the operator, 2026-11-25, chat d219ba90 05:53: "We've got actions tagged as speech now"), not
    words about them ("is my name", "has gone")."""
    first = re.match(r"\s+([a-z]+)\b", rest)
    if first is None:
        return False
    word = first.group(1)
    return word not in ACTIONS["not_acts"] and (word.endswith("s") or word in ACTIONS["irregular"].values())


def reheaded(runs: Sequence[Mapping[str, Any]], people: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The runs with a line that is a structured line already read as one, never wrapped in another head (the
    operator, 2026-11-25, chat d219ba90 05:26, "More mangled quotes": a say line "Delphine Halloway (to Inspector
    Mira Kettle): \"Marr.\"" saved as Delphine Halloway (to everyone): "Delphine Halloway (to ...): "Marr.""). A
    say line opening on a present person's head ("Name (to X): ...", "Name: ...") or on their name and an act with a
    quote after it ("Name straightens up... \"...\"") is that person's line or lines; each is a run of its own."""
    known = [{"id": str(one["id"]), "name": str(one["name"])} for one in people if str(one.get("name") or "").strip()]
    out: list[dict[str, Any]] = []
    for run in runs:
        for line in run.get("lines") or []:
            text = str(line.get("text") or "").strip()
            opened = next(
                (
                    one
                    for one in sorted(known, key=lambda one: -len(one["name"]))
                    if line.get("kind") == "say"
                    and text.startswith(one["name"])
                    and (
                        re.match(r"\s*(\([^)]*\)\s*)?:", text[len(one["name"]) :])
                        or (re.match(r"\s+[a-z]", text[len(one["name"]) :]) and re.search(r"[\"“]", text))
                        or _acts(text[len(one["name"]) :])
                    )
                ),
                None,
            )
            items = parse_player_lines(text, known) if opened is not None else []
            if not items:
                if out and out[-1]["speaker_id"] == run.get("speaker_id") and out[-1].get("_from") is run:
                    out[-1]["lines"].append(dict(line))
                else:
                    out.append({**run, "lines": [dict(line)], "_from": run})
                continue
            names = {one["id"]: one["name"] for one in known}
            for item in items:
                speaker = item.get("speaker_id") or None
                read = {key: item.get(key) for key in ("kind", "manner", "target_id", "target_name", "text")}
                named = names.get(str(speaker)) if speaker is not None else None
                out.append({"speaker_id": speaker, "speaker_name": named, "lines": [read], "_from": None})
    return [{key: value for key, value in run.items() if key != "_from"} for run in out]


def sentences(text: str) -> list[str]:
    """A text's sentences, never split inside quoted speech (live run, build58: Hesk's "...what they owe. That
    miller's got himself into..." split at "That", a world opener, and half his speech went to the narrator)."""
    found: list[str] = []
    start = 0
    for boundary in _BOUNDARY.finditer(text):
        head = text[: boundary.start()]
        if _open_quote(head):
            continue
        # Never after an abbreviation ("our Mrs. Halloway", chat d219ba90, 2026-11-25).
        last = re.search(r"([\w.]+)\.[\"”]?$", head)
        if last is not None and last.group(1).lower() in ACTIONS["abbreviations"]:
            continue
        found.append(text[start : boundary.start()])
        start = boundary.end()
    found.append(text[start:])
    return [one for one in found if one.strip()]


def screen_apart(text: str, open_: bool = False) -> tuple[list[tuple[bool, str]], bool]:
    """A narrator text's pieces in order, each (on a screen, text): its prose, and a screen block's lines one
    each, its tags each a line of their own; and whether a block is still open at its end (the formatter gives
    a block one item per line)."""
    pieces: list[tuple[bool, str]] = []
    rest = text
    while rest.strip():
        if open_:
            close = _SCREEN_CLOSE.search(rest)
            body = rest if close is None else rest[: close.start()]
            body = _SCREEN_OPEN.sub(lambda tag: f"{tag.group(0)}\n", body)
            pieces += [(True, one.strip()) for one in body.split("\n") if one.strip()]
            if close is None:
                return pieces, True
            pieces.append((True, close.group(0)))
            open_ = False
            rest = rest[close.end() :]
            continue
        found = _SCREEN_OPEN.search(rest)
        if found is None:
            pieces.append((False, rest.strip()))
            break
        if rest[: found.start()].strip():
            pieces.append((False, rest[: found.start()].strip()))
        open_ = True
        rest = rest[found.start() :]
    return pieces, open_


def present(verb: str) -> str:
    """A past-tense verb in the present, third person ("rose" rises, "walked" walks, "nodded" nods); a verb
    already in the present, or not a verb it knows, as it is."""
    word = verb.lower()
    irregular: Mapping[str, str] = ACTIONS["irregular"]
    if word in irregular:
        found = irregular[word]
    elif len(word) > 3 and word.endswith("ied"):
        found = word[:-3] + "ies"
    elif len(word) > 3 and word.endswith("ed"):
        base = word[:-2]
        if len(base) > 2 and base[-1] == base[-2] and base[-1] not in "ls" + _VOWELS:
            base = base[:-1]  # nodded: nod
        elif _syllables(base) == 1 and _cvc(base):
            base += "e"  # smiled: smile; hoped: hope
        found = base + ("es" if base.endswith(("s", "sh", "ch", "x", "z", "o")) else "s")
    else:
        return verb
    return found[:1].upper() + found[1:] if verb[:1].isupper() else found


def _syllables(word: str) -> int:
    return len(re.findall(r"[aeiouy]+", word))


def _cvc(word: str) -> bool:
    return len(word) >= 3 and word[-1] not in _VOWELS + "wxy" and word[-2] in _VOWELS and word[-3] not in _VOWELS


def short_names(name: str) -> list[str]:
    """What a person may be called besides their whole name: their first name and their last, never a title
    ("Old Hesk" is Hesk, never Old; "Inspector Mira Kettle" is Mira or Kettle), never a possessive ("The Boy's Father"
    is never "Boy's": that's the boy's)."""
    words = [
        word
        for word in name.split()
        if word.lower() not in ACTIONS["titles"] and not re.search(r"['\u2019]s$", word, re.IGNORECASE)
    ]
    return list(dict.fromkeys([*words[:1], *words[-1:]])) if len(name.split()) > 1 else []


def pronoun_of(person: Mapping[str, Any]) -> str | None:
    """A person's own pronoun: the one they carry ("pronoun"), else the one their description uses most
    (contract action_lines.pronoun_words); None when neither says."""
    said = person.get("pronoun")
    if said in ACTIONS["subject_pronouns"]:
        return str(said)
    words = re.findall(r"[a-z]+", str(person.get("description") or person.get("summary") or "").lower())
    counts = {pronoun: sum(word in forms for word in words) for pronoun, forms in ACTIONS["pronoun_words"].items()}
    ranked = sorted(counts.items(), key=lambda one: -one[1])
    if not ranked or ranked[0][1] == 0 or (len(ranked) > 1 and ranked[0][1] == ranked[1][1]):
        return None
    return str(ranked[0][0])


def antecedent(
    pronoun: str,
    recent: Sequence[str],
    people: Sequence[Mapping[str, Any]],
    strict: bool = False,
    besides: Sequence[str] = (),
) -> str | None:
    """Who a pronoun means: the nearest of ``recent`` (most recent last) whose own pronoun is it, or unknown
    (never when ``strict``: "their" is a group's unless the person is "they"); None when no one fits ("Her
    knuckles" after Bram Holloway's action is no action of his). Never one of ``besides``, the people the rest of
    its sentence names: "Her eyes flick to Inspector Mira Kettle" is never Mira's (the operator's Missing Merchant,
    chat f24fd2f9, 2026-12-08: saved as "Inspector Mira Kettle's eyes flick to Inspector Mira Kettle")."""
    by_id = {str(one["id"]): one for one in people}
    for id_ in reversed(recent):
        if id_ in besides:
            continue
        theirs = pronoun_of(by_id.get(id_) or {})
        if theirs == pronoun or (theirs is None and not strict):
            return id_
    return None


def _named_in(words: str, people: Sequence[Mapping[str, Any]]) -> list[str]:
    """The people a sentence's words name (whole name, first name or alias), as whole words."""
    named: list[str] = []
    for person in people:
        names = [str(person["name"]), *(str(alias) for alias in person.get("aliases") or [])]
        names += short_names(str(person["name"]))
        if any(one.strip() and re.search(rf"\b{re.escape(one.strip())}\b", words) for one in names):
            named.append(str(person["id"]))
    return named


def _bodily(words: str) -> bool:
    """Whether what a possessive owns is part of the person (contract action_lines.part_nouns, within its first three
    words: "weathered face", "gaze"), not a thing of theirs ("name is written", "signature"): the operator,
    2026-11-25, chat d219ba90, "Captain Vessa Doyle's name is written..." saved as her action."""
    return any(word in ACTIONS["part_nouns"] for word in re.findall(r"[a-z']+", words.lower())[:3])


def second_person(sentence: str) -> bool:
    """Whether a sentence opens on "you": the seat's perception ("You lean closer."), narration, never a person's
    action (chat d219ba90, 05:07, saved under Captain Vessa Doyle's name)."""
    first = re.match(r"\W*([\w']+)", sentence)
    return first is not None and first.group(1).lower() in ACTIONS["second_person"]


#: The most words a lead-in before a sentence's subject has ("Behind her,", "At the bar,").
LEAD_WORDS = 6


def _who(
    sentence: str, people: Sequence[Mapping[str, Any]], recent: Sequence[str], lead: bool = True
) -> tuple[str | None, str, bool]:
    """Whose action a sentence is, its words after the subject, and whether the subject is a possessive: a
    present person's name (whole, first name or alias) opening it, or a pronoun meaning one of ``recent``
    (antecedent), after a short lead-in when there is one ("Behind her, Corin Ashvale peeks out": the operator,
    2026-12-04, "Zero narration"). A possessive's words keep it ("'s spine stiffens"). (None, sentence, False) when
    neither."""
    stripped = sentence.lstrip()
    # Its own opening subject first ("he mutters, his voice rough": his, not a lead-in's); a lead-in only when no one
    # opens it.
    own = _who(stripped, people, recent, lead=False) if lead else None
    if own is not None and own[0] is not None:
        return own
    opened = re.match(r"([^,.;:!?\"\u201c]{1,40}),\s+(.+)", stripped, re.DOTALL) if lead else None
    if opened is not None and len(opened.group(1).split()) <= LEAD_WORDS:
        after = _who(opened.group(2), people, recent, lead=False)
        if after[0] is not None:
            return after
    if own is not None:
        return None, sentence, False
    for person in sorted(people, key=lambda one: -len(str(one["name"]))):
        names = [str(person["name"]), *(str(alias) for alias in person.get("aliases") or [])]
        names += short_names(str(person["name"]))
        for name in sorted({one.strip() for one in names if one.strip()}, key=len, reverse=True):
            match = re.match(rf"{re.escape(name)}(['\u2019]s\b)?\s+(.*)", stripped, re.DOTALL)
            if match is not None:
                owned = match.group(1) is not None
                if owned and not _bodily(match.group(2)):
                    # Her name, her report, her seal: a thing of hers, told by the narrator.
                    return None, sentence, False
                return str(person["id"]), f"'s {match.group(2)}" if owned else match.group(2), owned
    # A subject pronoun in a contraction ("She's been here since sundown", scen199's Ysolde, saved as "Ysolde Varrin
    # She's been here..."): theirs, the contraction kept as the stored form's ("'s been here...").
    short = re.match(r"(\w+)['\u2019](s|d|ll)\s+(.*)", stripped, re.DOTALL)
    if short is not None and short.group(1).lower() in ACTIONS["subject_pronouns"]:
        found = antecedent(short.group(1).lower(), recent, people, besides=_named_in(short.group(3), people))
        if found is not None:
            return found, f"'{short.group(2)} {short.group(3)}", True
    first = re.match(r"(\w+)\s+(.*)", stripped, re.DOTALL)
    word = first.group(1).lower() if first is not None else ""
    besides = _named_in(first.group(2), people) if first is not None else []
    if first is not None and word in ACTIONS["subject_pronouns"]:
        found = antecedent(word, recent, people, besides=besides)
        if found is not None:
            return found, first.group(2), False
    if first is not None and word in ACTIONS["possessive_openers"] and _bodily(first.group(2)):
        found = antecedent(ACTIONS["possessive_openers"][word], recent, people, strict=word == "their", besides=besides)
        if found is not None:
            return found, f"'s {first.group(2)}", True
    return None, sentence, False


def _opens_on_world(sentence: str) -> bool:
    """Whether a sentence opens on the world, not a person (contract action_lines.world_openers)."""
    first = re.match(r"\W*(\w+)", sentence)
    return first is not None and first.group(1).lower() in ACTIONS["world_openers"]


def _possessed(sentence: str, people: Sequence[Mapping[str, Any]]) -> bool:
    """Whether a sentence opens on a possessive ("Old Hesk's weathered face tightens", "His gaze lingers..."):
    asked only when no one present it could mean was found (_who), when it is narration."""
    stripped = sentence.lstrip()
    first = re.match(r"\W*(\w+)", stripped)
    if first is not None and first.group(1).lower() in ACTIONS["possessive_openers"]:
        return True
    for person in people:
        for name in [str(person["name"]), *short_names(str(person["name"])), *(person.get("aliases") or [])]:
            if name.strip() and stripped.startswith(f"{name.strip()}'s"):
                return True
    return False


def _own_words(
    line: Mapping[str, Any], sentence: str, speaker: str, people: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]] | None:
    """A character's own sentence with no person as its subject, as their lines: a quote-led one is their
    speech, and a tag after it with them as subject ("...," he mutters) their action; None when it opens on
    the world or a possessive of no one present (narration). Their plain words are their speech, as their
    plain reply is: never "Narrator:" in their own message (live run, build58)."""
    if _opens_on_world(sentence) or _possessed(sentence, people):
        return None
    said = {**line, "speaker_id": speaker, "kind": "say", "manner": line.get("manner") or None}
    if not sentence.lstrip().startswith(('"', "“")):
        return [{**said, "text": sentence.strip()}]
    quoted = " ".join(part.strip() for part in _QUOTED.findall(sentence) if part.strip()).rstrip(",;: ")
    tail = _QUOTED.sub("", sentence).strip(" ,;:")
    lines = [{**said, "text": quoted}] if quoted else []
    if not tail:
        return lines
    actor, rest, owned = _who(tail, people, [speaker])
    if actor != speaker or not re.match(r"[\w']", rest):
        return None
    blank = {"manner": None, "target_id": None, "target_name": None}
    return [*lines, {**blank, "speaker_id": speaker, "kind": "do", "text": rest if owned else _action(rest)}]


def _said(
    line: Mapping[str, Any], sentence: str, speaker: str, people: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """A quote-led sentence of a person's (``"The ink," she murmurs, more to herself...``) as their lines: the quoted
    words their speech, and a tag after it with them as subject their action; a tag about anyone else is narration."""
    blank = {"manner": None, "target_id": None, "target_name": None}
    quoted = " ".join(part.strip() for part in _QUOTED.findall(sentence) if part.strip()).rstrip(",;: ")
    tail = _QUOTED.sub("", sentence).strip(" ,;:")
    said = {**line, "speaker_id": speaker, "kind": "say", "manner": line.get("manner") or None}
    lines = [{**said, "text": quoted}] if quoted else []
    if not tail:
        return lines
    actor, rest, owned = _who(tail, people, [speaker])
    if actor == speaker and re.match(r"[\w']", rest):
        return [*lines, {**blank, "speaker_id": speaker, "kind": "do", "text": rest if owned else _action(rest)}]
    return [*lines, {**blank, "speaker_id": None, "kind": "narrate", "text": tail}]


def _quote_speaker(
    sentence: str, people: Sequence[Mapping[str, Any]], recent: Sequence[str], lines: Sequence[Mapping[str, Any]]
) -> str | None:
    """Whose a quote in the narration is: the person its tag makes the subject ("she murmurs"), else, with no tag,
    the person whose line it follows (Delphine Halloway's "There was... an incident..." after her own action, chat
    d219ba90); None when the tag is about no one present, or nothing of a person's comes before it."""
    tail = _QUOTED.sub("", sentence).strip(" ,;:")
    if tail:
        actor, _rest, _owned = _who(tail, people, recent)
        return actor
    before = lines[-1] if lines else None
    if before is not None and before.get("speaker_id") is not None and before.get("kind") in ("do", "say"):
        return str(before["speaker_id"])
    return None


def _action(rest: str) -> str:
    """An action's words in the simple present: its first verb ("rose from her seat." rises from her seat.) and every
    perfect, progressive or negated past in it (in_present)."""
    first = re.match(r"(\w+)(.*)", rest, re.DOTALL)
    return in_present(f"{present(first.group(1))}{first.group(2)}" if first is not None else rest)


def _third(verb: str) -> str:
    """A participle or past as the present, third person ("drifted" drifts, "gone" goes)."""
    found = ACTIONS["participles"].get(verb.lower())
    return str(found) if found is not None else present(verb)


def _base(third: str) -> str:
    """A third-person present as its base form ("moves" move, "watches" watch, "goes" go, "carries" carry)."""
    word = third.lower()
    if word == "is":
        return "be"
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("sses", "shes", "ches", "xes", "zes", "oes")):
        return word[:-2]
    return word[:-1] if word.endswith("s") else word


def in_present(text: str) -> str:
    """An action's perfect, progressive and negated pasts in the simple present (the operator, 2026-12-04: "it should
    be present always"): "hasn't moved" doesn't move, "has drifted" drifts, "had been watching" is watching, "was
    watching" is watching, "didn't move" doesn't move, "wasn't" isn't."""
    told = re.sub(r"\b(?:hasn't|hadn't|haven't)\s+been\b", "isn't", text, flags=re.IGNORECASE)
    told = re.sub(
        r"\b(?:hasn't|hadn't|haven't|didn't)\s+(\w+)",
        lambda found: f"doesn't {_base(_third(found.group(1)))}",
        told,
        flags=re.IGNORECASE,
    )
    told = re.sub(r"\b(?:had|has|have)\s+been\s+(\w+ing)\b", r"is \1", told, flags=re.IGNORECASE)
    told = re.sub(
        r"\b(?:had|has|have)\s+(\w+)",
        lambda found: (
            _third(found.group(1))
            if found.group(1).lower() in ACTIONS["participles"] or found.group(1).lower().endswith("ed")
            else found.group(0)
        ),
        told,
        flags=re.IGNORECASE,
    )
    told = re.sub(r"\bwasn't\b", "isn't", told, flags=re.IGNORECASE)
    told = re.sub(r"\bwas\s+(\w+ing)\b", r"is \1", told, flags=re.IGNORECASE)
    return told


def _named(text: str, people: Sequence[Mapping[str, Any]]) -> str | None:
    """The last present person a text names, or None."""
    at, found = -1, None
    for person in people:
        for name in [str(person["name"]), *short_names(str(person["name"])), *(person.get("aliases") or [])]:
            for match in re.finditer(rf"\b{re.escape(str(name))}\b", text):
                if match.start() > at:
                    at, found = match.start(), str(person["id"])
    return found


def action_lines(
    runs: Sequence[Mapping[str, Any]], people: Sequence[Mapping[str, Any]]
) -> tuple[list[dict[str, Any]], list[str]]:
    """The runs with every present person's action an action line of theirs, in present tense, and the
    sentences that weren't (for the formatter's second try). Speech is left as it is."""
    names = {str(one["id"]): str(one["name"]) for one in people}
    lines: list[dict[str, Any]] = []
    wrong: list[str] = []
    # Who a pronoun may mean, the most recent last.
    recent: list[str] = []
    # Which lines are a screen block's, and whether one is open.
    screen: set[int] = set()
    on_screen = False
    done: list[dict[str, Any]] = []
    for run in reheaded(quotes_whole(runs), people):
        if run.get("speaker_id") is None and run.get("speaker_name"):
            # Someone the formatter named who isn't in the cast yet (saved under their name, made a person on save):
            # their run as it is. Read as narration it lost its subject (build96's Tavern Start, chat cfdc7d97: "The
            # thin man scrambles backward" saved as the narrator's "scrambles backward").
            done += _grouped(lines, names, screen)
            lines, screen = [], set()
            done.append({**run, "lines": [dict(line) for line in run.get("lines") or []]})
            continue
        # In a character's own run, "he" or "she" first means that character.
        if run.get("speaker_id") is not None:
            recent.append(str(run["speaker_id"]))
        for line in run.get("lines") or []:
            kind = line.get("kind")
            text = str(line.get("text") or "")
            speaker = run.get("speaker_id")
            if kind == "narrate" or speaker is None:
                pieces, on_screen = screen_apart(text, on_screen)
                for shown, piece in pieces:
                    if shown:
                        # A screen's line is the narrator's, as written.
                        screen.add(len(lines))
                        lines.append({**line, "speaker_id": None, "kind": "narrate", "text": piece})
                        continue
                    for sentence in sentences(piece):
                        if speaker is None and sentence.lstrip()[:1] in ('"', "\u201c"):
                            # A quote in the narration is the speech of whom its tag names, or of whoever just acted.
                            voice = _quote_speaker(sentence, people, recent, lines)
                            if voice is not None:
                                wrong.append(sentence.strip())
                                lines.extend(_said(line, sentence, voice, people))
                                recent.append(voice)
                                continue
                        actor, rest, owned = _who(sentence, people, recent)
                        if actor is None or not (owned or re.match(r"\w", rest)) or rest[:1] in ('"', "\u201c"):
                            # In a character's own run, a sentence without a person as subject is their words unless it
                            # opens on the world ("The ferry bumps...", live run 2026-11-24) or a possessive: then it's
                            # narration.
                            # The seat's perception ("You lean closer.") is the narrator's, in anyone's run.
                            own = (
                                None
                                if speaker is None or second_person(sentence)
                                else _own_words(line, sentence, str(speaker), people)
                            )
                            if own is not None:
                                lines.extend(own)
                                continue
                            if speaker is not None:
                                wrong.append(sentence.strip())
                            lines.append({**line, "speaker_id": None, "kind": "narrate", "text": sentence})
                            mentioned = _named(sentence, people)
                            if mentioned is not None:
                                recent.append(mentioned)
                            continue
                        wrong.append(sentence.strip())
                        lines.append(
                            {
                                "speaker_id": actor,
                                "kind": "do",
                                "manner": None,
                                "target_id": None,
                                "target_name": None,
                                "text": rest if owned else _action(rest),
                            }
                        )
                        recent.append(actor)
                continue
            if kind == "do":
                # A sentence of it that opens on the world ("The ferry bumps against the post", live run 2026-11-24,
                # in Old Hesk's own turn) is narration, never the actor's action; the rest stay one action line.
                own_part: list[str] = []
                for whole in sentences(text) or [text]:
                    # An action carrying a quote is the action and the person's speech (chat d219ba90: "Tamsin Reed
                    # \"Different batches can fade...\" She straightens up" saved as one action line).
                    at = min((whole.find(mark) for mark in ('"', "\u201c") if mark in whole), default=-1)
                    if at >= 0:
                        before = whole[:at].strip().rstrip(",:;").strip()
                        if before:
                            own_part.append(before)
                        if own_part:
                            lines.append(_own_line(line, speaker, " ".join(own_part), people, names, wrong))
                            own_part = []
                        wrong.append(f"{names.get(str(speaker), '')} {whole}".strip())
                        lines.extend(_said(line, whole[at:], str(speaker), people))
                        continue
                    sentence = whole
                    # The seat's perception ("You lean closer.") and a thing of someone's in the stored form ("'s name
                    # is written ...") are narration, never this person's action.
                    thing = re.match(r"['\u2019]s\s+(.*)", sentence, re.DOTALL)
                    if second_person(sentence) or (thing is not None and not _bodily(thing.group(1))):
                        if own_part:
                            lines.append(_own_line(line, speaker, " ".join(own_part), people, names, wrong))
                            own_part = []
                        told = sentence if thing is None else f"{names.get(str(speaker), '')}{sentence}"
                        wrong.append(f"{names.get(str(speaker), '')} {sentence}".strip())
                        lines.append({**line, "speaker_id": None, "kind": "narrate", "text": told})
                        continue
                    actor, rest, owned = _who(sentence, people, [*recent, str(speaker)])
                    if owned and actor is not None:
                        # "Old Hesk's weathered face tightens" in his own turn: his action, as Old Hesk's ...
                        if own_part:
                            lines.append(_own_line(line, speaker, " ".join(own_part), people, names, wrong))
                            own_part = []
                        wrong.append(f"{names.get(str(speaker), '')} {sentence}".strip())
                        lines.append({**line, "speaker_id": actor, "kind": "do", "text": rest})
                        continue
                    world = _opens_on_world(sentence) and actor is None
                    if world or _possessed(sentence, people):
                        if own_part:
                            lines.append(_own_line(line, speaker, " ".join(own_part), people, names, wrong))
                            own_part = []
                        wrong.append(f"{names.get(str(speaker), '')} {sentence}".strip())
                        lines.append({**line, "speaker_id": None, "kind": "narrate", "text": sentence})
                    else:
                        own_part.append(sentence)
                if own_part:
                    lines.append(_own_line(line, speaker, " ".join(own_part), people, names, wrong))
            else:
                lines.append({**line, "speaker_id": speaker})
            recent.append(str(speaker))
    return [*done, *_grouped(lines, names, screen)], wrong


def _own_line(
    line: Mapping[str, Any],
    speaker: Any,
    text: str,
    people: Sequence[Mapping[str, Any]],
    names: Mapping[str, str],
    wrong: list[str],
) -> dict[str, Any]:
    """An action line of the speaker's, its own subject taken off and its first verb in the present."""
    actor, rest, owned = _who(text, people, [str(speaker)])
    # Their own name before an aside ("Kettle, who's been silent until now, taps her pipe", chat d219ba90) is the
    # name the stored form already gives: stored "Inspector Mira Kettle, who's been silent...", never "Kettle Kettle".
    name = names.get(str(speaker), "")
    for form in sorted({name, *short_names(name)} - {""}, key=len, reverse=True):
        if re.match(rf"{re.escape(form)},\s", text):
            fixed = text[len(form) :]
            wrong.append(f"{name} {text}".strip())
            return {**line, "speaker_id": speaker, "text": fixed}
    fixed = rest if owned and actor == str(speaker) else _action(rest if actor == str(speaker) else text)
    if fixed != text:
        wrong.append(f"{names.get(str(speaker), '')} {text}".strip())
    return {**line, "speaker_id": speaker, "text": fixed}


def _grouped(
    lines: Sequence[Mapping[str, Any]], names: Mapping[str, str], screen: set[int] | None = None
) -> list[dict[str, Any]]:
    """Lines into runs again: one per stretch of the same speaker (the narrator's sentences one paragraph, a
    screen block's lines each their own)."""
    runs: list[dict[str, Any]] = []
    shown = screen or set()
    for at, line in enumerate(lines):
        speaker = line.get("speaker_id")
        joins = at not in shown and at - 1 not in shown
        if joins and speaker is None and runs and runs[-1]["speaker_id"] is None and runs[-1]["lines"]:
            previous = runs[-1]["lines"][-1]
            runs[-1]["lines"][-1] = {**previous, "text": f"{previous['text']} {line['text']}".strip()}
            continue
        if runs and runs[-1]["speaker_id"] == speaker:
            runs[-1]["lines"].append(dict(line))
            continue
        runs.append(
            {
                "speaker_id": speaker,
                "speaker_name": names.get(str(speaker)) if speaker is not None else None,
                "lines": [dict(line)],
            }
        )
    return runs
