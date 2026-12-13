# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schema-constrained turns (the operator, 2026-11-21): the model answers JSON ``{"items": [...]}``, so
every beat is credited by construction, never by splitting prose.

The twin of client/src/features/chat/structured.ts, held to contract/structured-cases.json.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.OutputFlags import seat_spans, with_flag  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.PlayerLines import format_player_lines  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.VoiceGuard import (  # type: ignore[import-not-found]
    echo_of,
    instruction_echo,
    replay_of,
    roll_echo,
    unmarked,
)

STRUCTURED: dict[str, Any] = CONTRACT["structured"]
_MANNERS: list[str] = list(CONTRACT["player_lines"]["manners"])
PLAYER_LINES: dict[str, Any] = CONTRACT["player_lines"]
_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f"}


# A speech line's own tag: who, to whom, then the quoted words (the shape run_text writes).
_TAGGED = re.compile(r"([^()\n:\"\u201c\u201d]{2,60}?) \(to ([^)\n]+)\): [\"\u201c](.*?)[\"\u201d]", re.DOTALL)


def turn_schema() -> dict[str, Any]:
    """The JSON schema for one turn; ``text`` comes last, so an item's other fields are known first."""

    def nullable(description: str) -> dict[str, Any]:
        return {"type": ["string", "null"], "description": description}

    descriptions = STRUCTURED["descriptions"]
    return {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": list(STRUCTURED["kinds"])},
                        "speaker": nullable(descriptions["speaker"]),
                        "target": nullable(descriptions["target"]),
                        "manner": {"type": ["string", "null"], "enum": [*_MANNERS, None]},
                        "text": {"type": "string", "description": descriptions["text"]},
                    },
                    "required": ["kind", "speaker", "target", "manner", "text"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["items"],
        "additionalProperties": False,
    }


def _read_string(source: str, at: int) -> tuple[str, int]:
    """A JSON string from ``at`` (past its opening quote): its value so far, and the index past its close."""
    value: list[str] = []
    index = at
    while index < len(source):
        char = source[index]
        if char == '"':
            return "".join(value), index + 1
        if char == "\\":
            if index + 1 >= len(source):
                break
            following = source[index + 1]
            if following == "u":
                digits = source[index + 2 : index + 6]
                if len(digits) < 4:
                    break
                value.append(chr(int(digits, 16)))
                index += 6
                continue
            value.append(_ESCAPES.get(following, following))
            index += 2
            continue
        value.append(char)
        index += 1
    return "".join(value), -1


def partial_items(source: str) -> list[dict[str, Any]]:
    """The items in a (possibly unfinished) answer, as far as they can be read."""
    items: list[dict[str, Any]] = []
    key = re.search(r'"items"\s*:\s*\[', source)
    if key is None:
        return items
    index = key.end()

    def skip(at: int, chars: str) -> int:
        while at < len(source) and source[at] in chars:
            at += 1
        return at

    while True:
        index = skip(index, " \t\r\n,")
        if index >= len(source) or source[index] != "{":
            return items
        index += 1
        item: dict[str, Any] = {"fields": {}, "has_text": False, "text": "", "closed": False}
        items.append(item)
        while True:
            index = skip(index, " \t\r\n,")
            if index >= len(source):
                return items
            if source[index] == "}":
                item["closed"] = True
                index += 1
                break
            if source[index] != '"':
                return items
            name, end = _read_string(source, index + 1)
            if end == -1:
                return items
            index = skip(end, " \t\r\n")
            if index >= len(source) or source[index] != ":":
                return items
            index = skip(index + 1, " \t\r\n")
            if index >= len(source):
                return items
            if source[index] == '"':
                value, end = _read_string(source, index + 1)
                if name == "text":
                    item["has_text"] = True
                    item["text"] = value
                elif end != -1:
                    item["fields"][name] = value
                if end == -1:
                    return items
                index = end
            else:
                token = re.match(r"[^,}\s]+", source[index:])
                if token is None or index + len(token.group(0)) >= len(source):
                    return items
                if name != "text":
                    item["fields"][name] = None if token.group(0) == "null" else token.group(0)
                index += len(token.group(0))


def _same(a: str, b: str) -> bool:
    return a.strip().lower() == b.strip().lower()


def _called(person: Mapping[str, Any], said: str) -> bool:
    """Whether ``said`` is this person: their name, or an alias, among them how the party sees them unnamed (Naming.py
    described_people; run100's chaos-corin, chat c4db49d3: "The barrel-armed landlady" was Mags Thornbury's line, saved
    as a narrator's under that label)."""
    return _same(str(person["name"]), said) or any(_same(str(alias), said) for alias in person.get("aliases") or [])


class ItemStream:
    """A streaming answer read as it comes; an item in the seat's name ends it (``cut``)."""

    def __init__(self, people: Sequence[Mapping[str, Any]], seat_name: str) -> None:
        self.people = people
        self.seat_name = seat_name
        self.mode = "unknown"
        self.cut = False
        self.text = ""
        self._sent: list[dict[str, Any]] = []

    def feed(self, chunk: str) -> list[dict[str, Any]]:
        self.text += chunk
        if self.mode == "unknown":
            stripped = self.text.lstrip()
            if not stripped:
                return []
            self.mode = "json" if stripped[0] == "{" else "text"
        if self.mode != "json" or self.cut:
            return []
        events: list[dict[str, Any]] = []
        for index, item in enumerate(partial_items(self.text)):
            if index >= len(self._sent):
                self._sent.append({"started": False, "length": 0, "ended": False})
            state = self._sent[index]
            kind = item["fields"].get("kind")
            if not state["started"]:
                if not (item["closed"] or (item["has_text"] and isinstance(kind, str))):
                    break
                if kind not in STRUCTURED["kinds"]:
                    state["started"] = state["ended"] = True
                    continue
                speaker = None if kind == "narrate" else item["fields"].get("speaker")
                if speaker is not None and self.seat_name and _same(speaker, self.seat_name):
                    self.cut = True
                    break
                state["started"] = True
                speaker_id = (
                    next((str(person["id"]) for person in self.people if _same(str(person["name"]), speaker)), None)
                    if speaker is not None
                    else None
                )
                events.append(
                    {
                        "type": "item_start",
                        "item": {
                            "index": index,
                            "kind": kind,
                            "speaker": speaker,
                            "speaker_id": speaker_id,
                            "target": item["fields"].get("target"),
                            "manner": item["fields"].get("manner"),
                        },
                    }
                )
            if state["ended"]:
                continue
            if len(item["text"]) > state["length"]:
                events.append({"type": "item_text", "index": index, "delta": item["text"][state["length"] :]})
                state["length"] = len(item["text"])
            if item["closed"]:
                state["ended"] = True
                events.append({"type": "item_end", "index": index, "text": item["text"]})
            else:
                break
        return events


def structured_runs(
    items: Sequence[Mapping[str, Any]],
    people: Sequence[Mapping[str, Any]],
    seat_name: str,
    latest: str = "",
    kept: Collection[str] = (),
    retold: Collection[str] = (),
) -> dict[str, Any]:
    """The finished items as messages, one per run of the same speaker, every item kept as written (the operator,
    2026-12-13: nothing a model writes is dropped, cut or rewritten on its own). What the checks find in an item (an
    echo, the table's words, the seat's own doing) is a flag on its run (OutputFlags), never a cut; ``cut`` is always
    False and stays for the callers' shape."""
    runs: list[dict[str, Any]] = []
    for item in items:
        fields = dict(item["fields"])
        kind = fields.get("kind")
        if not item["closed"] or kind not in STRUCTURED["kinds"]:
            continue
        # The table's mark on a roll line read back (prompt.roll_mark) is never the story's: scen195, 2026-12-13, saved
        # "[Roll] The half-orc dockhand (to Sister Maelis Varn): ..." as his line.
        whole = unmarked(str(item["text"])).strip()
        # A speech line written as a beat ("The barrel-armed landlady (to Fennick Quill): \"What ...?\"" as narration,
        # scen195, 2026-12-13) is that speaker's say; one tagged as the seat stays as written, the model's, never the
        # seat's (flagged seat_acted below).
        tagged = _TAGGED.fullmatch(whole)
        if tagged is not None and not (seat_name and _same(tagged.group(1), seat_name)):
            kind, whole = "say", tagged.group(3).strip()
            fields.update(kind="say", speaker=tagged.group(1).strip(), target=tagged.group(2).strip())
        if not whole:
            continue
        # A beat that only echoes the person's own latest line, repeats the prompt's own instructions
        # (VoiceGuard.instruction_echo) or the table's roll line: kept, flagged.
        found: Any = None
        found = with_flag(found, "instruction_echo", [whole] if instruction_echo(whole) else [], seat_name)
        found = with_flag(found, "table_line", [whole] if roll_echo(whole) else [], seat_name)
        echoed = (kind != "say" and latest and echo_of(whole, latest)) or str(item["text"]) in retold
        found = with_flag(found, "retold", [whole] if echoed else [], seat_name)
        said = None if kind == "narrate" else (str(fields.get("speaker") or "").strip() or None)
        if said is not None and seat_name and _same(said, seat_name):
            found = with_flag(found, "seat_acted", [whole], seat_name)
        # Nor anyone else's line that tells what the seat does ("Fennick Quill slides off the bar ..." credited to the
        # landlady, and Corin's "Fennick Quill looks up at Corin Ashvale. 'We need ...'": scen190, 2026-12-12). The
        # seat's name then a lowercase word: "Fennick Quill, look at this" is spoken to them.
        # Nor one that is the seat's own, by its speech tag ("Fennick Quill (to everyone): ...") or, in a beat that is
        # no speech, its possessive ("Fennick Quill's fingers find the clasp."): scen195, 2026-12-13. Said aloud,
        # "Fennick Quill's right" is someone's opinion.
        seat = re.escape(seat_name)
        mine = "(?:['\u2019]s)?" if kind != "say" else ""
        owned = rf"\s*[\"'\u201c]?{seat}{mine}\s+[a-z]|\s*{seat}\s*[(:]"
        if said is not None and seat_name and not _same(said, seat_name) and re.match(owned, whole):
            found = with_flag(found, "seat_acted", [whole], seat_name)
        # Narration that tells what the seat does by choice (seat_cut would have cut there): flagged, kept whole.
        if said is None and seat_name:
            found = with_flag(found, "seat_acted", seat_spans(whole, seat_name, kept), seat_name)
        text = whole
        person = next((one for one in people if _called(one, said)), None) if said is not None else None
        speaker_id = str(person["id"]) if person is not None else None
        speaker_name = said if said is not None and person is None else None
        target_name = str(fields.get("target") or "").strip()
        # A line aimed at its own speaker (Zephyrex RPG's live test: "Old Hesk (to Old Hesk)") is said to self (the
        # operator, 2026-12-13: a "to self" speech option; contract player_lines.self).
        if target_name and said is not None and _same(target_name, said):
            target_name = str(PLAYER_LINES["self"])
        target = next((one for one in people if _called(one, target_name)), None) if target_name else None
        manner = fields.get("manner")
        line = {
            "speaker_id": speaker_id,
            "kind": "narrate" if said is None else kind,
            "manner": (manner if manner in _MANNERS else "speak") if kind == "say" else None,
            "target_id": str(target["id"]) if target is not None else None,
            "target_name": target_name if target is None and target_name else None,
            "text": text,
        }
        if runs and runs[-1]["speaker_id"] == speaker_id and runs[-1]["speaker_name"] == speaker_name:
            runs[-1]["lines"].append(line)
        else:
            runs.append({"speaker_id": speaker_id, "speaker_name": speaker_name, "lines": [line], "flags": None})
        for one in found or []:
            runs[-1]["flags"] = with_flag(runs[-1]["flags"], str(one["kind"]), one["spans"], seat_name)
    return {"runs": runs, "cut": False}


def _capital(text: str) -> str:
    """The text with its first letter a capital (after any opening quote or markup)."""
    match = re.search(r"[A-Za-z]", text)
    if match is None or not match.group().islower() or text[: match.start()].strip(" \"'\u201c*_([") != "":
        return text
    return text[: match.start()] + match.group().upper() + text[match.end() :]


def run_text(run: Mapping[str, Any], people: Sequence[Mapping[str, Any]]) -> str:
    """A run's saved text: the narrator's prose as paragraphs, anyone else's as their structured lines."""
    if run["speaker_id"] is None and run["speaker_name"] is None:
        # A sentence opens with a capital, even one opening on a description (the operator's 2026-11-25 chat: "a human
        # heir to ashgrove manor swallows hard").
        return "\n\n".join(_capital(str(line["text"])) for line in run["lines"])
    known = [*people, {"id": "", "name": run["speaker_name"] or ""}] if run["speaker_id"] is None else list(people)
    return str(format_player_lines([{**line, "speaker_id": run["speaker_id"] or ""} for line in run["lines"]], known))


def retold_texts(
    items: Sequence[Mapping[str, Any]], earlier: Sequence[str], told: Sequence[str] = ()
) -> frozenset[str]:
    """The items' texts that replay the story so far, or restate a line the turn was told (``told``:
    VoiceGuard.replay_of): kept and flagged retold by structured_runs, never dropped."""
    return frozenset(
        str(item["text"])
        for item in items
        if replay_of(f'"{item["text"]}"' if item["fields"].get("kind") == "say" else str(item["text"]), earlier, told)
        is not None
    )
