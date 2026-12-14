# SPDX-License-Identifier: AGPL-3.0-or-later
"""The map follows the story (the operator, 2026-11-21): after a round, each person whose do line moves them
is asked where they now are, among real places only (WorldTick's options). No movement, no model call.

The twin of client/src/features/world/mapStep.ts, held to contract/map-step-cases.json.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.WorldTick import tick_options  # type: ignore[import-not-found]

MAP_STEP: dict[str, Any] = CONTRACT["map_step"]


def movers(items: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Each person whose do lines move them, with what they did (their do lines joined)."""
    found: dict[str, list[str]] = {}
    for item in items:
        if item["kind"] != "do" or item["speaker_id"] is None:
            continue
        words = re.split(r"[^\w']+|[\d_]+", str(item["text"]).lower())
        if not any(word in words for word in MAP_STEP["movement_words"]):
            continue
        found.setdefault(str(item["speaker_id"]), []).append(str(item["text"]))
    return [{"id": id_, "action": " ".join(actions)} for id_, actions in found.items()]


def line_leaves(line: str) -> bool:
    """Whether a line leaves the place it is in: an exit phrase, its words in order, not followed by one of
    exit_not_before (contract map_step.$exit_not_before)."""
    words = re.findall(r"[\w']+", line.lower())
    never = [str(one).split() for one in MAP_STEP["exit_not_before"]]
    for phrase in (str(one).split() for one in MAP_STEP["exit_words"]):
        for start in range(len(words) - len(phrase) + 1):
            if words[start : start + len(phrase)] != phrase:
                continue
            after = words[start + len(phrase) :]
            if not any(after[: len(one)] == one for one in never):
                return True
    return False


def named_in(name: str, line: str) -> bool:
    """Whether the line names the place, as a whole name."""
    return bool(name.strip()) and re.search(rf"(?<![\w']){re.escape(name.strip().lower())}(?![\w'])", line) is not None


def map_questions(
    moving: Sequence[Mapping[str, str]],
    persons: Sequence[Mapping[str, Any]],
    locations: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, str]], dict[str, str | None]]:
    """One question per mover, what each option picks (a location id), and staying as the fallback."""
    real = {location["id"]: location for location in locations}
    questions: dict[str, dict[str, Any]] = {}
    picks: dict[str, dict[str, str]] = {}
    fallbacks: dict[str, str | None] = {}
    for mover in moving:
        person = next((one for one in persons if one["id"] == mover["id"]), None)
        if person is None:
            continue
        here = person.get("location_id")
        options = tick_options(
            {**person, "routine": None, "motivations": [mover["action"]]}, locations, {"day": 1, "time": "00:00"}
        )
        # A place that holds the one they're in is offered only when the line leaves (contract map_step.$exit_words).
        holding: set[str] = set()
        at = real.get(here) if here is not None else None
        while at is not None and at.get("parent_id") and str(at["parent_id"]) not in holding:
            holding.add(str(at["parent_id"]))
            at = real.get(at["parent_id"])
        # Unless the line names it (build90's suite, The Haunted Manor: "walks down the drive to Hollin's End" from the
        # manor in it could only stay).
        action = str(mover["action"]).lower()
        leaves = line_leaves(action)
        options = [
            id_
            for id_ in options
            if leaves or id_ not in holding or named_in(str((real.get(id_) or {}).get("name") or ""), action)
        ]

        # Already where their own line takes them: arrived, asked nothing (contract map-step-cases.$arrived).
        def place_name(id_: str) -> str:
            return str((real.get(id_) or {}).get("name") or "")

        if (
            here is not None
            and names_place(action, place_name(here))
            and not any(names_place(action, place_name(id_)) for id_ in options if id_ != here)
        ):
            continue
        if len(options) < (1 if here is None else 2):
            continue
        labels: dict[str, str] = {}
        # Each place said with what the world says of it (scen106, 2026-12-09: "slips into the strongroom" moved Pip to
        # the Old Library Undercroft, three bare names, though the Customs House he was in holds the strongroom and the
        # undercroft lies under it). A place the world says nothing of is said by its name.
        described: dict[str, str] = {}
        for id_ in options:
            place = str(real[id_]["name"]) if id_ in real else id_
            parent = real.get((real.get(id_) or {}).get("parent_id")) if id_ == here else None
            shown = (
                str(MAP_STEP["stay_within"]).replace("{{place}}", place).replace("{{parent}}", str(parent["name"]))
                if parent is not None
                else place
            )
            label, count = (f"Stay at {shown}" if id_ == here else place), 2
            while label in labels:
                label, count = f"{place} ({count})", count + 1
            labels[label] = id_
            described[label] = str((real.get(id_) or {}).get("summary") or "").strip() or place
        questions[mover["id"]] = {
            "type": "choice",
            "instructions": MAP_STEP["instructions"]
            .replace("{{name}}", str(person["name"]))
            .replace("{{action}}", mover["action"]),
            "criteria": described,
        }
        picks[mover["id"]] = labels
        fallbacks[mover["id"]] = here
    return questions, picks, fallbacks


def names_place(text: str, place: str) -> bool:
    """Whether a line names a place: its whole name, or two of its words together ("the Customs House" for "Harrowgate
    Customs House"), case aside."""
    told = " ".join(re.findall(r"[a-z0-9']+", text.lower()))
    words = re.findall(r"[a-z0-9']+", place.lower())
    if not words or words[0] == "stay":
        return False
    # Small words make no span: "of the" names no place.
    small = {"the", "a", "an", "of", "at", "in", "on", "to", "and", "by"}
    spans = [" ".join(words)] + [
        f"{first} {second}" for first, second in itertools.pairwise(words) if first not in small and second not in small
    ]
    return any(re.search(rf"\b{re.escape(span)}\b", told) for span in spans)


def sure_moves(
    answers: Mapping[str, Any] | None,
    picks: Mapping[str, Mapping[str, str]],
    level: float,
    questions: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """The answers a mover acts on: one below the level (contract decide_certainty "map_step: move") is dropped, so they
    stay (scen106, 2026-12-09: "slips through the warehouse doors" moved to The Leaning Lantern at 0.37 of three, the
    doors locked), unless the mover's own line names the place chosen (scen190, 2026-12-12: "goes the three streets
    down to the Customs House on the quay" chose the Customs House at 0.56 beside the town around it, and stayed), and
    then it is sure. Answers to anything but a mover's question pass as they are."""
    sure: dict[str, Any] = {}
    for key, one in (answers or {}).items():
        probability = one.get("probability") if isinstance(one, Mapping) else None
        if key in picks and isinstance(probability, (int, float)) and float(probability) < level:
            asked = str(((questions or {}).get(key) or {}).get("instructions") or "")
            if not names_place(asked, str(one.get("choice") or "")):
                continue
            # Kept as sure, past every bar after this one (scen203, 2026-12-14: the Customs House at 0.42, kept here,
            # then dropped by tick_moves' world_tick certainty of 0.5, and the seat stayed at the Lantern).
            one = {**one, "probability": 1.0}
        sure[key] = one
    return sure


def unsure_moves(
    raw: Mapping[str, Any] | None,
    sure: Mapping[str, Any],
    picks: Mapping[str, Mapping[str, str]],
    fallbacks: Mapping[str, str | None],
    actions: Mapping[str, str],
    new_label: str,
) -> dict[str, Any]:
    """The sure answers, and for a mover with none (contract map_step.$unsure_moves): a listed place their own line
    names, else the decider's new place when it beats staying by new_place_over_stay."""
    found = dict(sure)
    ratio = float(MAP_STEP["new_place_over_stay"])
    for mover, labels in picks.items():
        action = actions.get(mover, "")
        stay = next((label for label, pick in labels.items() if pick == fallbacks.get(mover)), None)
        named = [label for label in labels if label not in (stay, new_label) and names_place(action, label)]
        if mover in found:
            # A sure "somewhere not listed" never outweighs a listed place the mover's own line names (scen200's
            # back-to-the-lantern, 2026-12-14: "heads back through the alley to the Leaning Lantern's cellar" chose
            # the new place at 0.69 over The Leaning Lantern at 0.15, and made a place called "Leaning Lantern's").
            if named and (found[mover] or {}).get("choice") == new_label:
                found[mover] = {"choice": max(named, key=len), "probability": 1.0}
            continue
        if named:
            found[mover] = {"choice": max(named, key=len), "probability": 1.0}
            continue
        answer = (raw or {}).get(mover)
        if not isinstance(answer, Mapping) or answer.get("choice") != new_label:
            continue
        scored = answer.get("scores")
        scores: Mapping[str, Any] = scored if isinstance(scored, Mapping) else {}
        staying = float(scores.get(stay, 0.0)) if stay is not None else 0.0
        if float(answer.get("probability") or 0.0) >= ratio * staying:
            found[mover] = answer
    return found


def seat_place(
    seat_id: str | None,
    persons: Sequence[Mapping[str, Any]],
    locations: Sequence[Mapping[str, Any]],
    moves: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Where the seat's character is after the round's moves, and whether this round moved them.

    The banner's place (the operator, 2026-11-21): server truth, never the narrator's word.
    """
    if seat_id is None:
        return {"seat_location": None, "seat_moved": False}
    own = [move for move in moves if move["person_id"] == seat_id]
    listed = next((person.get("location_id") for person in persons if person["id"] == seat_id), None)
    at = own[-1]["to"] if own else listed
    place = next((location for location in locations if location["id"] == at), None) if at is not None else None
    return {
        "seat_location": (
            {"id": place["id"], "name": place["name"], "chain": place_chain(place, locations)}
            if place is not None
            else None
        ),
        "seat_moved": any(move["from"] != move["to"] for move in own),
    }


def place_chain(place: Mapping[str, Any], locations: Sequence[Mapping[str, Any]]) -> list[str]:
    """A place's chain up to its top (the operator, 2026-11-23: "Locations are fully qualified": the
    banner's subtitle, up to the planet or system in 40k and the region in D&D), nearest first."""
    by_id = {str(location["id"]): location for location in locations}
    chain: list[str] = []
    seen = {str(place["id"])}
    parent = place.get("parent_id")
    while parent is not None and str(parent) in by_id and str(parent) not in seen:
        seen.add(str(parent))
        above = by_id[str(parent)]
        chain.append(str(above["name"]))
        parent = above.get("parent_id")
    return chain


def scene_changed(previous: str | None, current: Mapping[str, Any] | None) -> bool:
    """Whether the banner shows (the operator, 2026-11-23: "The location banner marks a scene change in
    the VTT only (a new map, including another level), never moving within a scene"): the current
    scene isn't the one the chat last saw."""
    if current is None or not current.get("id"):
        return False
    return previous != str(current["id"])


def banner_due(previous: str | None, current: Mapping[str, Any] | None) -> bool:
    """Whether a map step shows the banner: the scene changed from the one the chat's banner last marked
    (ChatModel.banner_scene_id; scene_changed). A chat with none yet takes its current scene as seen, never a
    change: its opening already showed it (the operator, 2026-11-24: "Got another random ass location banner",
    when the previous scene was kept only in process memory and a restart forgot it)."""
    return previous is not None and scene_changed(previous, current)


SCENE: dict[str, Any] = MAP_STEP["scene"]


def group_heads(person: Mapping[str, Any]) -> list[str]:
    """A group's head noun, plural and singular: "Hollowroot Goblins" is named by "goblins" or "a goblin" (the build83
    suite, 2026-11-27: the story's goblins never matched the group, so the ambush's foes were never asked onto the
    scene and the fight had no one to strike). A group is a monster whose name ends in a plural, or anyone whose name
    reads as a band ("Ysolde's Rivermen", "The Magistrate's Boatmen": run100's ysolde, 2026-12-05, "The rivermen move
    forward as one, cudgels raised" never named the npc group, so it was never asked and fought on the party's side).
    A plural in -men is one too ("rivermen", "a riverman")."""
    words = str(person.get("name") or "").split()
    head = words[-1].lower() if len(words) > 1 else ""
    monster = "monster" in (person.get("kind"), person.get("person_kind"))
    band = (bool(words) and words[0].lower() == "the") or any(re.search(r"['\u2019]s$", word) for word in words[:-1])
    if not (monster or band) or len(head) < 4:
        return []
    if head.endswith("men"):
        return [head, head[:-3] + "man"]
    if not head.endswith("s") or head.endswith("ss"):
        return []
    return [head, head[:-3] + "y" if head.endswith("ies") else head[:-1]]


def _named(text: str, person: Mapping[str, Any]) -> bool:
    """Whether the text names the person: their name or an alias, whole, or without a leading article (the live
    run, 2026-11-24: "The Bloated Drowned Thing" was never matched by "a bloated drowned thing heaves…", so the
    fight never asked about its foe)."""
    lowered = text.lower()
    names = [str(person.get("name") or ""), *(str(alias) for alias in person.get("aliases") or [])]
    names += [re.sub(r"^(?:the|a|an)\s+", "", name, flags=re.IGNORECASE) for name in names]
    names += group_heads(person)
    return any(
        name.strip() and re.search(rf"(?<![\w']){re.escape(name.strip().lower())}(?![\w'])", lowered) for name in names
    )


def scene_text(round_turns: Sequence[Mapping[str, Any]]) -> str:
    """A round's story lines for the scene step, its roll lines left out: the stakes and results say who attacks and
    who has yet to act, never who comes or goes, and they named everyone in a fight, so each was asked (Self Hosted
    AI's replay of scen198's described, 2026-12-13: a scene call's time is its question count times its state length,
    15 to 23 s for 11 questions on 5,600 characters, and the label calls queued behind it for up to 39 s)."""
    return "\n".join(str(turn["content"]) for turn in round_turns if turn.get("channel") != "roll")


def scene_questions(
    text: str, people: Sequence[Mapping[str, Any]], on_scene: Sequence[str], seat: str | None
) -> dict[str, dict[str, Any]]:
    """One question per person the round's lines name (the seat's own character aside: the player moves
    them): on the scene, whether they're still here; off it, whether they've arrived. None named, none."""
    here = set(on_scene)
    questions: dict[str, dict[str, Any]] = {}
    for person in people:
        if str(person["id"]) == seat or not _named(text, person):
            continue
        present = str(person["id"]) in here
        template = SCENE["stay_question"] if present else SCENE["arrive_question"]
        options = [SCENE["stays"], SCENE["leaves"]] if present else [SCENE["arrives"], SCENE["absent"]]
        questions[f"scene_{person['id']}"] = {
            "type": "choice",
            "instructions": str(template).replace("{{name}}", str(person["name"])),
            "criteria": {str(option): str(SCENE["meanings"][option]) for option in options},
        }
    return questions


# Leaving said in so many words, read without a model (the live run, 2026-11-24: after the GM sent Old Hesk away,
# the decision model answered "still here" at 0.97 for every scene step, and his token stayed). A sentence that
# names the person (or a pronoun right after naming them) with one of these, and no negation, is a departure.
LEAVING = re.compile(
    r"\b(leaves|left|departs?|departed|goes off|went off|walks? (?:off|away|out)|walked (?:off|away|out)|"
    r"heads? (?:off|away|out|back)|headed (?:off|away|out|back)|is sent (?:away|off)|was sent (?:away|off)|"
    r"sends? (?:\w+ )?(?:away|off)|"
    r"poles? (?:the \w+ )?(?:away|back|off)|poled (?:the \w+ )?(?:away|back|off)|exits?|exited|vanish(?:es|ed)|"
    r"disappears?|disappeared|is gone|out of sight|takes? (?:his|her|their) leave|took (?:his|her|their) leave)\b",
    re.IGNORECASE,
)
NEGATED = re.compile(
    r"\b(not|n't|never|refuses?|refused|won't|wouldn't|doesn't|didn't|stays?|stayed|remains?)\b", re.IGNORECASE
)


#: What "left" means in a line that isn't anyone leaving: hit points left (the VTT's own attack line, "Brannoc Two-Fists
#: attacks Fennick Quill (rolled 10): hit, 4 damage; 23 HP left.", took Brannoc off the scene in run101's chaos-corin,
#: chat 0ce6b7af, and the fire bolt at him found no foe), a left hand, the left side.
NOT_LEAVING = re.compile(
    r"\b(?:hp|hit points?|points?|health|\d+)\s+left\b|\b(?:his|her|their|its|my|your|the|a)\s+left\b|"
    r"['\u2019]s\s+left\b|\bleft\s+(?:hand|arm|side|flank|eye|ear|leg|foot|shoulder|cheek|wing)\b|\(rolled \d+\)",
    re.IGNORECASE,
)


def departures(text: str, people: Sequence[Mapping[str, Any]], on_scene: Sequence[str], seat: str | None) -> list[str]:
    """The people on the scene whom the lines plainly send away: a sentence naming them (or, right after a
    sentence naming them, one whose subject is a pronoun) with a leaving phrase and no negation. A rolled result or
    a count of what is left is never a departure (NOT_LEAVING)."""
    here = set(on_scene)
    sentences = [one.strip() for one in re.split(r"(?<=[.!?])\s+|\n+", text) if one.strip()]
    gone: list[str] = []
    for person in people:
        pid = str(person["id"])
        if pid == seat or pid not in here:
            continue
        last_named = False
        for sentence in sentences:
            named = _named(sentence, person)
            pronoun_led = re.match(r"^(he|she|they)\b", sentence, re.IGNORECASE) is not None
            leaving = LEAVING.search(sentence) and not NEGATED.search(sentence) and not NOT_LEAVING.search(sentence)
            if (named or (last_named and pronoun_led)) and leaving:
                gone.append(pid)
                break
            last_named = named or (last_named and pronoun_led)
    return gone


def scene_changes(answers: Mapping[str, Any] | None, questions: Mapping[str, Any]) -> list[dict[str, str]]:
    """The scene moves the answers make: {person_id, change: "left" | "arrived"}; staying is none."""
    changes: list[dict[str, str]] = []
    for key in questions:
        answer = (answers or {}).get(key)
        choice = answer.get("choice") if isinstance(answer, Mapping) else None
        person_id = key.removeprefix("scene_")
        if choice == SCENE["leaves"]:
            changes.append({"person_id": person_id, "change": "left"})
        elif choice == SCENE["arrives"]:
            changes.append({"person_id": person_id, "change": "arrived"})
    return changes


#: What a mover's new-place option picks: a place made once the answer names it (contract map_step.$new_place).
NEW_PLACE = "\u0000new-place"


def new_place_name(text: str, known: Sequence[str], generic: bool = True) -> tuple[str, str] | None:
    """The new place a round names, and the sentence that says it (contract map_step.$new_place): a proper name with a
    kind of place in, just after or beside it, or one the line goes into ("The Copper Kettle tavern", "into The Copper
    Kettle, a narrow tavern" name "The Copper Kettle"), never one the world or its people already have; else, with
    ``generic``, the kind of place said ("towards the tavern" makes "The Tavern"); None when neither."""
    nouns = [str(one) for one in MAP_STEP["place_nouns"]]
    noun = "|".join(re.escape(one) for one in sorted(nouns, key=len, reverse=True))

    # Known names compared without a leading article or a possessive ending (scen200, 2026-12-14: "to the Leaning
    # Lantern's cellar" read "Leaning Lantern's" as no known name beside "The Leaning Lantern", and made it a place).
    def bare(name: str) -> str:
        return re.sub(r"['\u2019]s$", "", re.sub(r"^the\s+", "", name.strip().casefold()))

    taken = {bare(name) for name in known if name.strip()}
    sentences = [one.strip() for one in re.split(r"(?<=[.!?])\s+|\n+", text) if one.strip()]
    proper = re.compile(
        rf"\b((?:The\s+)?[A-Z][\w'\u2019-]*(?:\s+(?:of\s+the\s+|of\s+)?[A-Z][\w'\u2019-]*){{0,3}})(?:\s+({noun})\b)?"
    )
    for sentence in sentences:
        for match in proper.finditer(sentence):
            name = match.group(1).strip()
            words = [one for one in name.split() if one.casefold() not in {"the", "of"}]
            folded = name.casefold()
            if not words or any(bare(name) in one or one in bare(name) for one in taken):
                continue
            # Someone's ("Fennick's tools", scen195) is a person's, never a place, unless a kind of place follows it.
            owner = re.sub(r"['\u2019]s$", "", folded)
            if owner != folded and match.group(2) is None:
                continue
            # The name holds a kind of place, or one follows it ("The Copper Kettle tavern"), or is set beside one ("The
            # Copper Kettle, a narrow tavern"), or the line goes into it ("ducks into The Copper Kettle"); a sentence's
            # first word alone ("Fog rolls in") never does.
            after = sentence[match.end() :]
            beside = re.match(rf"\s*,\s*(?:a|an|the)\s+(?:[\w'\u2019-]+\s+){{0,2}}(?:{noun})\b", after, re.IGNORECASE)
            into = re.search(r"\b(?:into|to|towards?|inside|enters?|reach(?:es)?)\s+$", sentence[: match.start()], re.I)
            if match.group(2) is None and words[-1].casefold() not in nouns and beside is None and into is None:
                continue
            if match.start() == 0 and len(words) == 1 and match.group(2) is None:
                continue
            return name, sentence
    for sentence in reversed(sentences if generic else []):
        said = re.search(rf"\b(?:the|a|an)\s+(?:[\w'\u2019-]+\s+){{0,2}}?({noun})\b", sentence, re.IGNORECASE)
        # A part of a place is no place: "to the warehouse doors" goes to a door (scen195, 2026-12-13).
        parts = "|".join(re.escape(str(one)) for one in MAP_STEP["place_parts"])
        if said is not None and re.match(rf"\s+(?:{parts})\b", sentence[said.end() :], re.IGNORECASE):
            said = None
        # Someone's or somewhere's ("the Leaning Lantern's cellar") is a part of what owns it, never a new place
        # (scen200, 2026-12-14).
        if said is not None and re.search(r"['\u2019]s\s", said.group(0)):
            said = None
        if said is not None:
            kind = f"The {said.group(1).capitalize()}"
            if bare(kind) not in taken:
                return kind, sentence
    return None
