# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the checks find in a model's line, kept beside it as written (contract output_flags; the operator, 2026-12-13:
"You've been covering up prompt flaws by auto rewriting and trying to pass that off as quality and it ends now"). The
checks that used to drop, cut or rewrite a reply (seat_cut, without_instruction_lines, the store's table-line rule)
only find here: each finding is a flag {kind, note, spans} on the saved line, and the person picks Rewrite, Fork or
Dismiss. Nothing in this module changes a reply.

The twin of client/src/features/chat/outputFlags.ts, held to contract/output-flags-cases.json.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.VoiceGuard import (  # type: ignore[import-not-found]
    instruction_echo,
    roll_echo,
    seat_cut,
    unmarked,
    voice_seat_cut,
)

FLAGS: Mapping[str, Any] = CONTRACT["output_flags"]
_ENDED = re.compile(r"([.!?\u2026][\"\u201d\u2019']?)\.$")


def _span(text: str) -> str:
    one = " ".join(str(text).split())
    limit = int(FLAGS["span_characters"])
    return one if len(one) <= limit else one[: limit - 1].rstrip() + "…"


def flag(kind: str, spans: Iterable[str], seat: str = "") -> dict[str, Any] | None:
    """A finding of ``kind`` with the words it found, its note filled; None when it found nothing."""
    found = [_span(span) for span in spans if str(span).strip()]
    if not found:
        return None
    if kind not in FLAGS["kinds"]:
        raise ValueError(f"Unknown flag kind: {kind}")
    note = (
        str(FLAGS["notes"][kind])
        .replace("{{seat}}", seat or "the player")
        .replace("{{spans}}", str(FLAGS["spans_joiner"]).join(found))
    )
    # A span that ends its own sentence ends the note too: "...: Sorry." never "...: Sorry..".
    return {"kind": kind, "note": _ENDED.sub(r"\1", note), "spans": found}


def with_flag(flags: Sequence[Mapping[str, Any]] | None, kind: str, spans: Iterable[str], seat: str = "") -> Any:
    """``flags`` with one more finding (none added when it found nothing; null stays null): a kind already flagged
    gains the new spans (each once, its note filled again), else the finding is added, at most max_flags."""
    new = [str(span) for span in spans if str(span).strip()]
    had = next((one for one in flags or [] if one["kind"] == kind), None)
    if had is not None:
        found = flag(kind, [*had["spans"], *(span for span in map(_span, new) if span not in had["spans"])], seat)
        return [found if one is had else dict(one) for one in flags or []]
    found = flag(kind, new, seat)
    if found is None:
        return [dict(one) for one in flags] if flags else None
    return [*(dict(one) for one in flags or []), found][: int(FLAGS["max_flags"])]


def merged(*lists: Sequence[Mapping[str, Any]] | None, seat: str = "") -> list[dict[str, Any]] | None:
    """Flags from several checks as one list, one per kind with every span found (with_flag); None when empty."""
    out: Any = None
    for flags in lists:
        for one in flags or []:
            out = with_flag(out, str(one["kind"]), one["spans"], seat)
    return out or None


def carried(runs: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]] | None:
    """Every run's flags as one list, to carry across a step that groups lines into new runs (action_lines)."""
    return merged(*(run.get("flags") for run in runs))


def checked_flags(value: Sequence[Mapping[str, Any]] | None) -> list[dict[str, Any]] | None:
    """Flags as a request may set them: each a known kind with a note and its spans; at most max_flags."""
    if value is None:
        return None
    if len(value) > int(FLAGS["max_flags"]):
        raise ValueError(f"At most {FLAGS['max_flags']} flags")
    checked: list[dict[str, Any]] = []
    for one in value:
        kind = str(one.get("kind") or "")
        if kind not in FLAGS["kinds"]:
            raise ValueError(f"Unknown flag kind: {kind}")
        note = str(one.get("note") or "").strip()
        if not note:
            raise ValueError("A flag needs its note")
        spans = [_span(str(span)) for span in one.get("spans") or [] if str(span).strip()]
        checked.append({"kind": kind, "note": note[:1000], "spans": spans})
    return checked or None


def table_lines(text: str) -> list[str]:
    """The lines of a story line that only repeat the table's own words: a roll, its stated outcomes or a hold."""
    return [
        line.strip()
        for line in str(text).split("\n")
        if line.strip() and (line.lstrip().startswith("[Roll]") or roll_echo(unmarked(line)))
    ]


def instruction_lines(text: str) -> list[str]:
    """The lines that only repeat one of the prompt's instructions (instruction_echo)."""
    return [line.strip() for line in str(text).split("\n") if line.strip() and instruction_echo(line)]


def seat_spans(text: str, seat: str, kept: Collection[str] = (), narrating: bool = True) -> list[str]:
    """Where a reply writes what the seat does by choice, says, thinks or feels: the text from the first such sentence
    on (what seat_cut / voice_seat_cut would have cut), as one span; none when it writes none."""
    if not seat or not str(text).strip():
        return []
    cut = seat_cut(text, seat, kept) if narrating else voice_seat_cut(text, seat)
    rest = str(text)[len(cut) :] if str(text).startswith(cut) else ""
    return [rest.strip()] if rest.strip() else []


def found(
    text: str, seat: str, kept: Collection[str] = (), narrating: bool = True
) -> list[dict[str, Any]] | None:
    """Every finding of the save-time checks on a model's line, as flags; None when there are none."""
    flags: Any = None
    flags = with_flag(flags, "instruction_echo", instruction_lines(text), seat)
    flags = with_flag(flags, "table_line", table_lines(text), seat)
    flags = with_flag(flags, "seat_acted", seat_spans(text, seat, kept, narrating), seat)
    return flags or None
