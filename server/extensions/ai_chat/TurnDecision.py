# SPDX-License-Identifier: AGPL-3.0-or-later
"""Who speaks next, by the decision model (the operator, 2026-11-21): a choice among the cast the AI
plays (unmuted, never the person's seat), the AI GM interjecting (not when the person is the GM), or a
pause for the person's input; what the model is told depends on the person's seat.

The twin of client/src/features/chat/turnDecision.ts, held to contract/turn-decision-cases.json.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.PlayerLines import without_narrator_label  # type: ignore[import-not-found]

DECIDE_TURN: dict[str, Any] = CONTRACT["decide_turn"]
PRESENCE: dict[str, Any] = DECIDE_TURN["presence"]


def _names(text: str, name: str) -> bool:
    """Whether a line names a member: their full name or their first name, as a whole word."""
    full = name.strip()
    first = full.split()[0] if full.split() else ""
    # A title's article is no name: "The Acolyte" is never "The".
    usable = len(first) >= 3 and first != full and first.lower() not in ("the", "a", "an")
    words = [full, *([first] if usable else [])]
    return any(
        word and re.search(rf"(^|[^\w]|_){re.escape(word)}($|[^\w]|_)", text, re.IGNORECASE) is not None
        for word in words
    )


def _inside(location: str, scene: str, parents: Mapping[str, str | None]) -> bool:
    at: str | None = location
    for _step in range(32):
        if at is None:
            return False
        if at == scene:
            return True
        at = parents.get(at)
    return False


def present_cast(cast: Sequence[Mapping[str, Any]], presence: Mapping[str, Any]) -> dict[str, list[str]]:
    """Who is in the scene and who a line reaches by vox: a token in the VTT scene when it has any;
    else a wiki location at or inside the scene's; else they spoke or were named in the recent lines, or
    are of the party (the chat's cast) with nowhere known. Away but on vox: reached when the last line
    names them or a vox word.

    A scene with no tokens on it says nothing about who is there (Zephyrex RPG's live blocker,
    2026-11-23: a campaign just started had no tokens, so no one was present and no one could speak)."""
    recent = list(presence["recent"])[-int(PRESENCE["recent"]) :]
    tokens = presence["tokens"] or None
    scene = presence["scene_location"]
    party = set(presence.get("party") or [])

    def here(member: Mapping[str, Any]) -> bool:
        if tokens is not None:
            # A token decides, and so does the latest line: whoever speaks or is named there is here, the scene not
            # yet moved with them (contract decide_turn.presence.$latest).
            latest = recent[-int(PRESENCE["latest"]) :]
            return member["id"] in tokens or any(
                line["speaker_id"] == member["id"] or _names(line["text"], member["name"]) for line in latest
            )
        location = presence["person_locations"].get(member["id"])
        if scene is not None and location is not None:
            return _inside(location, scene, presence["location_parents"])
        if any(line["speaker_id"] == member["id"] or _names(line["text"], member["name"]) for line in recent):
            return True
        return member["id"] in party and location is None

    last = recent[-1]["text"] if recent else ""
    vox_called = any(_names(last, word) for word in PRESENCE["vox_words"])
    present = [str(member["id"]) for member in cast if here(member)]
    vox = [
        str(member["id"])
        for member in cast
        if member["id"] not in present
        and member["id"] in presence["vox"]
        and (vox_called or _names(last, member["name"]))
    ]
    return {"present": present, "vox": vox}


def turn_seat(chat_seat: str | None, playing: bool) -> str:
    """The person's seat: the GM's, a character's, or none."""
    if chat_seat == "gm":
        return "gm"
    return "character" if chat_seat == "player" or playing else "none"


def turn_question(
    cast: Sequence[Mapping[str, Any]],
    muted: Sequence[str],
    seated_id: str | None,
    seat: str,
    player: str,
    reachable: Sequence[str] | None = None,
    after_person: bool = False,
    on_vox: bool = False,
    just_spoke: str | None = None,
) -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    """The decision model's question, and what each of its options picks. With ``reachable``, only those
    cast members are options; after the person's own line there is no pause, so someone answers. ``just_spoke``,
    whoever wrote the latest line, isn't offered again until someone else has had a turn (the operator's dev chat,
    2026-12-04, "It's also talking in circles": Sister Maelis Varn took four turns running)."""

    def fill(text: str) -> str:
        return text.replace("{{player}}", player)

    picks: dict[str, dict[str, str]] = {}
    for member in cast:
        if member["id"] in muted or member["id"] == seated_id or (just_spoke and str(member["id"]) == just_spoke):
            continue
        if reachable is not None and member["id"] not in reachable:
            continue
        base = str(member["name"]).strip() or "Someone"
        name, count = base, 2
        while name in picks:
            name, count = f"{base} ({count})", count + 1
        picks[name] = {"kind": "character", "id": str(member["id"])}
    if seat != "gm":
        picks[DECIDE_TURN["gm"]] = {"kind": "gm"}
    if not after_person:
        picks[fill(DECIDE_TURN["pause"][seat])] = {"kind": "pause"}
    # "On vox" only when someone is (the operator, 2026-11-25: "The decision model prompts are mentioning vox in DnD").
    rule = PRESENCE["rule_vox"] if on_vox else PRESENCE["rule"]
    instructions = fill(DECIDE_TURN["instructions"][seat]) + ("" if reachable is None else rule)
    question = {"type": "choice", "instructions": instructions, "criteria": list(picks)}
    return question, picks


def pause_question(
    picks: Mapping[str, Mapping[str, str]], seat: str, player: str
) -> tuple[dict[str, Any], dict[str, dict[str, str]]] | None:
    """The first of two rounds (the operator, 2026-12-13: "Two rounds. Just players turn or continue storytelling. If
    it rolls continue storytelling then roll for whom."): the pause turn_question offered, or the story going on; None
    when it offered no pause (after the person's own line someone answers). On "continue", turn_question is asked
    again with no pause, for whom."""
    pause = next((label for label, pick in picks.items() if pick.get("kind") == "pause"), None)
    if pause is None:
        return None
    options = {pause: {"kind": "pause"}, str(DECIDE_TURN["continue"]): {"kind": "continue"}}
    instructions = str(DECIDE_TURN["continue_instructions"][seat]).replace("{{player}}", player)
    # What each option means, where it has been measured (contract decide_turn.$continue_criteria).
    meant = DECIDE_TURN["continue_criteria"].get(seat)
    criteria: list[str] | dict[str, str] = (
        {
            pause: str(meant["pause"]).replace("{{player}}", player),
            str(DECIDE_TURN["continue"]): str(meant["continue"]).replace("{{player}}", player),
        }
        if meant
        else list(options)
    )
    return {"type": "choice", "instructions": instructions, "criteria": criteria}, options


def turn_pick(answer: Mapping[str, Any] | None, picks: Mapping[str, Mapping[str, str]]) -> dict[str, str] | None:
    """What the decision model's answer picks, or None when it named no option."""
    if not isinstance(answer, Mapping) or "choice" not in answer:
        return None
    pick = picks.get(str(answer["choice"]))
    return dict(pick) if pick is not None else None


def _state_line(name: str, text: str) -> str:
    """A story line as the decision model reads it, "Name: text", labelled once (run97/98, next_turn on chat 68b3c588:
    the GM seat's own line read back as "GM: Narrator: Rain hammers..."): the narrator's own label comes off its
    text, and a line that names its speaker already ("Mags Thornbury (to everyone): ...", "Mags vaults the bar") isn't
    labelled again, as the prompt's history does (79c4658)."""
    told = str(without_narrator_label(str(text))).lstrip()
    if name and any(told.startswith(f"{name}{mark}") for mark in (" ", "'", "\u2019", ":")):
        return told
    return f"{name}: {told}"


def turn_state(lines: Sequence[Mapping[str, Any]], scene: Mapping[str, Any] | None = None) -> str:
    """What the decision model reads: the scene and who is in it (when known), then the story's last
    lines, each "Name: text": the window's lines, and back to the person's own latest line (a line marked "own") when it
    lies further back (scen199, 2026-12-14: the GM's answer to Fennick's line came as 13 lines, his line fell out of the
    12, and with no sight of it "Continue the story" won twice at 0.84 and 0.88; the GM, asked again with nothing new,
    retold its last reply)."""
    listed = list(lines)
    start = max(0, len(listed) - int(DECIDE_TURN["window"]))
    own = [at for at, line in enumerate(listed) if line.get("own")]
    if own:
        start = min(start, own[-1])
    story = "\n".join(_state_line(str(line["name"]), str(line["text"])) for line in listed[start:])
    if scene is None:
        return story

    def listed(names: Sequence[str]) -> str:
        return ", ".join(names) if names else str(PRESENCE["nobody"])

    header = [
        *([PRESENCE["scene"] + scene["place"]] if scene["place"] is not None else []),
        PRESENCE["present"] + listed(scene["present"]),
        *([PRESENCE["vox"] + listed(scene["vox"])] if scene["vox"] else []),
    ]
    return "\n".join(header) + "\n\n" + story
