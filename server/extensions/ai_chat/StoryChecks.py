# SPDX-License-Identifier: AGPL-3.0-or-later
"""Story checks (the operator, 2026-11-28: "What other decision model questions can we inject to help maintain
structure, sanity, cohesiveness and flow? ... Do all of it"): the decision model judges a story line against the
game's own records, never inventing anything.

Each check (contract/rpg_ai.json story_checks.checks) fires on cheap triggers (who wrote the line, words in it, what
the records hold), asks one question over a short state, and gives either a problem (the line contradicts the game:
wounds, inventory, secrets, place and time, outcomes, tone) or an event (the records follow the story: an item used
or picked up, the surroundings used in a fight, objectives settled, clues revealed, an attitude changed, a scene ended,
time passing, someone arriving, a stalled scene, a quiet player). Pure: the route (BLL_AI_StoryCheck.py) reads the
records into a context and applies the events.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]

STORY: dict[str, Any] = CONTRACT["story_checks"]
CHECKS: dict[str, dict[str, Any]] = STORY["checks"]
NONE: str = str(STORY["none"])


def _words(key: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{STORY['words'][key]})\b", re.IGNORECASE)


def _names(rows: Sequence[Mapping[str, Any]] | None) -> list[str]:
    return [str(row.get("name") or row) if isinstance(row, Mapping) else str(row) for row in rows or []]


def _lines_match(which: str, ctx: Mapping[str, Any]) -> bool:
    """Whose lines a check reads: the AI's (its narration or its characters), any, narration, or a flow round."""
    ai = ctx.get("role") == "ai"
    narration = bool(ctx.get("narration"))
    return {
        "ai": ai,
        "ai_character": ai and not narration and bool(ctx.get("speaker_id")),
        "ai_narration": ai and narration,
        "narration": narration,
        "any": True,
        "flow": bool(ctx.get("flow")),
    }.get(which, False)


def _triggered(key: str, spec: Mapping[str, Any], ctx: Mapping[str, Any]) -> bool:
    """Whether the line and the records give the check something to ask (no question without its options)."""
    line = str(ctx.get("line") or "")
    sheet: Mapping[str, Any] = ctx.get("sheet") or {}
    trigger = spec.get("trigger")
    if trigger == "sheet":
        hp, top = sheet.get("hp"), sheet.get("hp_max")
        hurt = isinstance(hp, (int, float)) and isinstance(top, (int, float)) and top > 0 and hp <= top / 2
        return bool(hurt or sheet.get("conditions"))
    if trigger == "item_words":
        return bool(sheet.get("gear")) and _words("item_words").search(line) is not None
    if trigger == "use_words":
        return bool(sheet.get("gear")) and _words("use_words").search(line) is not None
    if trigger == "take_words":
        return bool(ctx.get("items_here")) and _words("take_words").search(line) is not None
    if trigger == "fall_words":
        # Someone the VTT still has standing, and the line has words of a fight's end.
        return bool(ctx.get("in_combat") and ctx.get("standing")) and _words("fall_words").search(line) is not None
    if trigger == "combat_and_scene_words":
        return bool(ctx.get("in_combat") and ctx.get("tests")) and _words("scene_words").search(line) is not None
    if trigger == "time_words":
        return _words("time_words").search(line) is not None and (key != "place_time" or bool(ctx.get("place")))
    if trigger == "recent_rolls":
        return bool(ctx.get("rolls"))
    if trigger == "tone":
        return bool(str(ctx.get("tone") or "").strip())
    if trigger == "objectives":
        return bool(ctx.get("objectives"))
    if trigger == "clues":
        return bool(ctx.get("clues"))
    if trigger == "off_scene":
        return bool(ctx.get("off_scene"))
    if trigger == "every":
        every = int(STORY["flow_every"].get(key, 0) or 0)
        round_no = int(ctx.get("round") or 0)
        return every > 0 and round_no > 0 and round_no % every == 0 and len(ctx.get("present") or []) > 1
    if trigger == "always":
        if key == "knowledge":
            return bool(ctx.get("secrets"))
        return True
    return False


def spoken_entrance(speaker_id: str | None, own: bool, off_scene: Sequence[Mapping[str, Any]]) -> str | None:
    """The person a line brings onto the scene by being theirs: a cast member not on it whose line the story saved
    is there now (scen201's Tavern Start, 2026-12-14: the narrator gave the grey-hooded woman a line in the cellar,
    "watching from the shadows", the entrances check reads narration only, and the scene never had her, so at dawn
    she walked in from the alley a second time). The seat's own lines never move anyone."""
    if own or speaker_id is None:
        return None
    return speaker_id if any(str(one.get("id")) == speaker_id for one in off_scene) else None


def applicable(ctx: Mapping[str, Any]) -> list[str]:
    """The checks a line calls for, in the contract's order."""
    return [
        key for key, spec in CHECKS.items() if _lines_match(str(spec.get("lines")), ctx) and _triggered(key, spec, ctx)
    ]


def _fill(text: str, ctx: Mapping[str, Any]) -> str:
    sheet: Mapping[str, Any] = ctx.get("sheet") or {}
    clock: Mapping[str, Any] = ctx.get("clock") or {}
    conditions = ", ".join(str(one) for one in sheet.get("conditions") or [])
    values = {
        "name": str(ctx.get("speaker_name") or "They"),
        "hp": f"{sheet.get('hp')}/{sheet.get('hp_max')}" if sheet.get("hp") is not None else "unknown",
        "conditions": f" and is {conditions}" if conditions else "",
        "gear": ", ".join(_names(sheet.get("gear"))) or "nothing",
        "secrets": "; ".join(str(one) for one in ctx.get("secrets") or []),
        "when": f", {clock['time']} on day {clock.get('day') or '?'}" if clock.get("time") else "",
        "place": str(ctx.get("place") or "here"),
        "rolls": "; ".join(str(one) for one in ctx.get("rolls") or []),
        "tone": str(ctx.get("tone") or ""),
        "standing": ", ".join(_names(ctx.get("standing"))) or "no one",
        "item": str(ctx.get("item") or "something"),
        "who": str(ctx.get("who") or "someone else"),
    }
    return re.sub(r"\{\{(\w+)\}\}", lambda match: values.get(match.group(1), match.group(0)), text)


def item_reason(ctx: Mapping[str, Any], item: str) -> str:
    """The inventory check's reason with the thing named (contract story_checks inventory.reason_item)."""
    return _fill(str(CHECKS["inventory"]["reason_item"]), {**ctx, "item": item})


# Where a thing's words end: a word that starts what is done with it, a clause, or a person's name.
_ITEM_END = re.compile(
    r"\s+(?:on|at|to|from|into|onto|with|against|in|toward|towards|over|under|across|through|and|but|then|as|while|"
    r"before|after|for|so|until|because|which|that)\b|[.,;:!?\"\u201c\u201d]",
    re.IGNORECASE,
)


def item_in_line(line: str) -> str | None:
    """The thing a line has its speaker use, in the line's own words: what follows its first item word ("draws"),
    up to where what is done with it begins ("Mira pulls out her brass spyglass and sweeps the docks." gives "her
    brass spyglass"); at most four words, None when no item word has words after it. Read from the text, never a
    model's naming (the operator, 2026-12-13: the warning "still doesn't say what the item is")."""
    used = _words("item_words").search(line)
    if used is None:
        return None
    rest = line[used.end() :]
    # What opens or unlocks a thing is what it is done with ("unlocks the door with a silver key": the key).
    tool = re.search(r"\bwith\s+", rest, re.IGNORECASE) if used.group(0).lower() in ("opens", "unlocks") else None
    if tool is not None:
        rest = rest[tool.end() :]
    end = _ITEM_END.search(rest)
    words = (rest[: end.start()] if end is not None else rest).split()
    return " ".join(words[:4]) or None


def _source(ctx: Mapping[str, Any], name: str) -> list[Any]:
    """A check's records by name: what the speaker carries is on their sheet, the rest on the context itself."""
    if name == "gear":
        return list((ctx.get("sheet") or {}).get("gear") or [])
    return list(ctx.get(name) or [])


def options_of(key: str, ctx: Mapping[str, Any]) -> list[str]:
    """A check's options: its own, or the records' names with "none of them" last (never more than the contract's)."""
    spec = CHECKS[key]
    if "options" in spec:
        return [str(one) for one in spec["options"]]
    rows = _source(ctx, str(spec.get("options_from")))
    names = list(dict.fromkeys(name for name in _names(rows) if name.strip()))
    return [*names[: int(STORY["max_options"]) - 1], NONE]


def criteria_of(key: str, ctx: Mapping[str, Any]) -> list[str] | dict[str, str]:
    """A check's options as the decision model reads them: each with what it means when the contract says
    (scen200, 2026-12-14: a bare "hours" read 0.48 on a line that walks down a street, and the clock ran six hours
    in one scene), else the bare names."""
    options = options_of(key, ctx)
    meant = CHECKS[key].get("criteria")
    if not isinstance(meant, Mapping):
        return options
    return {one: str(meant.get(one) or "") for one in options}


def story_questions(keys: Sequence[str], ctx: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The decision model's questions, one per check, in the decide capability's choice shape."""
    return {
        key: {
            "type": "choice",
            "instructions": _fill(str(CHECKS[key]["question"]), ctx),
            "criteria": criteria_of(key, ctx),
        }
        for key in keys
    }


def story_state(ctx: Mapping[str, Any], keys: Sequence[str]) -> str:
    """What the decision model reads: the line alone (its speaker's), and for the flow checks the last few lines."""
    line = f"{ctx.get('speaker_name') or 'The GM'}: {str(ctx.get('line') or '').strip()}"
    if not any(CHECKS[key].get("lines") == "flow" for key in keys):
        return line
    recent = [str(one) for one in (ctx.get("recent") or [])][-int(STORY["state_lines"]) * 3 :]
    # The line asked about stands apart from what came before it (the operator's Missing Merchant, 2026-12-13: "Your
    # continuity checks are broken": with the flow checks the line sat unmarked among eighteen others, and Mira's
    # "adjusting her coat" was read against the whole window as something she doesn't carry).
    earlier = [one for one in recent if one != line]
    return "\n".join([str(STORY["earlier_label"]), *earlier, "", str(STORY["line_label"]), line])


def _sure(answer: Any) -> tuple[str | None, float]:
    if not isinstance(answer, Mapping) or answer.get("choice") is None:
        return None, 0.0
    probability = answer.get("probability")
    return str(answer["choice"]), float(probability) if isinstance(probability, (int, float)) else 1.0


def _chance(answer: Any, option: str) -> float:
    """How likely the model holds one option: its own score when the answer carries every option's (d1 does), else
    the chosen one's probability (1 when none is given), else 0. A problem is read this way, so a model leaning
    toward it without choosing it still counts (the story lab, 2026-11-28: knowledge's real secrets at 0.21-0.46)."""
    if not isinstance(answer, Mapping):
        return 0.0
    scores = answer.get("scores")
    if isinstance(scores, Mapping) and isinstance(scores.get(option), (int, float)):
        return float(scores[option])
    choice, probability = _sure(answer)
    return probability if choice == option else 0.0


def _row_named(rows: Sequence[Any] | None, name: str) -> Mapping[str, Any] | None:
    return next((row for row in rows or [] if isinstance(row, Mapping) and str(row.get("name")) == name), None)


def story_verdicts(
    answers: Mapping[str, Any] | None, keys: Sequence[str], ctx: Mapping[str, Any]
) -> dict[str, list[dict[str, Any]]]:
    """The problems and events the answers give, each only when the model is sure enough (story_checks.certainty)."""
    problems: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    for key in keys:
        spec = CHECKS[key]
        sure_at = float(spec.get("certainty", STORY["certainty"]))
        answer = (answers or {}).get(key)
        options = options_of(key, ctx)
        if spec["kind"] == "problem":
            if _chance(answer, options[1]) >= sure_at:
                problems.append({"check": key, "reason": _fill(str(spec["reason"]), ctx)})
            continue
        # A yes-or-no event, read by its second option's own score like a problem (the story lab: an end at 0.46).
        if key in ("scene_end", "stall"):
            if _chance(answer, options[1]) >= sure_at:
                events.append({"check": key, **({"nudge": str(spec["nudge"])} if key == "stall" else {})})
            continue
        choice, probability = _sure(answer)
        if choice is None or probability < sure_at:
            continue
        if key == "dispositions":
            if choice != "unchanged" and ctx.get("speaker_id"):
                events.append({"check": key, "person_id": str(ctx["speaker_id"]), "change": choice})
        elif key == "time_passing":
            minutes = int(spec["minutes"].get(choice, 0))
            if minutes > 0:
                events.append({"check": key, "minutes": minutes, "rest": choice if "rest" in choice else None})
        elif choice != NONE:
            row = _row_named(_source(ctx, str(spec.get("options_from"))), choice)
            events.append(
                {"check": key, "name": choice, **({"id": str(row["id"])} if row is not None and row.get("id") else {})}
            )
    return {"problems": problems, "events": events}


def round_rolls(history: Sequence[Mapping[str, Any]], playing_id: str | None, limit: int) -> list[str]:
    """This round's rolls: those after the seat's latest line on the branch, the last `limit` of them (build85's suite,
    2026-11-28: one Strength test, long settled, was every later line's "last roll", and six lines that had nothing to
    do with it were rewritten as contradicting it). The seat's line is the person's (role user) or their character's."""
    start = 0
    for index, turn in enumerate(history):
        speaker = str(turn.get("speaker_character_id") or "")
        seat = turn.get("role") == "user" or (playing_id is not None and speaker == str(playing_id))
        if seat and turn.get("channel") in ("ic", None):
            start = index + 1
    # Only what a roll came to: its result line ("Rolled 8 (6 on the die) against 15: fails. As stated: ..."), never the
    # outcomes stated before it, or a hold (the operator's Missing Merchant, 2026-12-13: Mira's failed lockpick
    # was followed by "the lock disengages", and the check, shown "Success: ... picks the lock" beside the result,
    # called it consistent at 0.77).
    rolls = [
        str(turn["content"])
        for turn in history[start:]
        if turn.get("channel") == "roll" and _ROLLED.search(str(turn["content"]))
    ]
    return rolls[-limit:] if limit > 0 else []


# A roll's result line, as the VTT's dice tell it.
_ROLLED = re.compile(r"\brolled \d+\b", re.IGNORECASE)


def theft_notes(state: Mapping[str, Any] | None) -> list[dict[str, str]]:
    """The latest thefts as the narrator's reminder notes (contract story_checks.$theft), newest last."""
    kept = int(STORY["theft_notes_kept"])
    thefts = [one for one in (state or {}).get("thefts") or [] if isinstance(one, Mapping)][-kept:] if kept > 0 else []
    notes = []
    for one in thefts:
        owner = str(one.get("owner") or "someone")
        seen = str(STORY["theft_seen"] if one.get("seen") else STORY["theft_unseen"]).replace("{{owner}}", owner)
        text = (
            str(STORY["theft_note"])
            .replace("{{thief}}", str(one.get("thief") or "Someone"))
            .replace("{{item}}", str(one.get("item") or "something"))
            .replace("{{owner}}", owner)
            .replace("{{seen}}", seen)
        )
        notes.append({"kind": "reminder", "text": text})
    return notes


def clue_lines(documents: Sequence[Mapping[str, Any]]) -> list[str]:
    """The scenario's clues: the bullet lines under a heading that names clues, in its documents' own words."""
    clues: list[str] = []
    for document in documents:
        under = False
        for raw in str(document.get("text") or "").splitlines():
            line = raw.strip()
            if re.match(r"^#{1,6}\s|^[A-Z][\w ]{2,40}:?$", line):
                under = re.search(r"\bclues?\b", line, re.IGNORECASE) is not None
                continue
            if under and re.match(r"^[-*•]\s+", line):
                clues.append(re.sub(r"^[-*•]\s+", "", line)[:200])
    return list(dict.fromkeys(clues))


def tone_of(documents: Sequence[Mapping[str, Any]]) -> str:
    """The scenario's tone, from a "Tone" section of its framing (its first line), else nothing."""
    for document in documents:
        match = re.search(r"(?:^|\n)\s*#*\s*Tone\s*:?\s*\n?(.+)", str(document.get("text") or ""), re.IGNORECASE)
        if match is not None and match.group(1).strip():
            return match.group(1).strip()[:200]
    return ""


def voice_question(ctx: Mapping[str, Any]) -> tuple[str, dict[str, dict[str, Any]]] | None:
    """Whose words an AI person's line is, among those present (contract story_checks.voice): the state (the story so
    far, then the line with its speaker's tag taken off) and the question; None for the narrator, the person's own
    line, or a scene with no one else to have said it."""
    speaker = str(ctx.get("speaker_name") or "")
    names = [str(one["name"]) for one in ctx.get("present") or [] if one.get("name")]
    if ctx.get("role") != "ai" or ctx.get("narration") or not speaker or len({*names, speaker}) < 2:
        return None
    line = re.sub(rf"(?im)^\s*{re.escape(speaker)}(?:['\u2019]s)?\s*(?:\([^)]*\))?\s*:?\s*", "", str(ctx["line"]))
    earlier = [str(one) for one in (ctx.get("recent") or [])][-int(STORY["voice"]["state_lines"]) :]
    state = "\n".join([str(STORY["earlier_label"]), *earlier, "", str(STORY["line_label"]), line.strip()])
    options = list(dict.fromkeys([speaker, *names]))
    return state, {"voice": {"type": "choice", "instructions": str(STORY["voice"]["question"]), "criteria": options}}


def voice_problem(answers: Mapping[str, Any] | None, ctx: Mapping[str, Any]) -> dict[str, Any] | None:
    """A problem when the decider is sure the line is someone else's words; None otherwise."""
    who, sure = _sure((answers or {}).get("voice"))
    if who is None or who == ctx.get("speaker_name") or sure < float(STORY["voice"]["certainty"]):
        return None
    return {"check": "voice", "reason": _fill(str(STORY["voice"]["reason"]), {**ctx, "who": who})}
