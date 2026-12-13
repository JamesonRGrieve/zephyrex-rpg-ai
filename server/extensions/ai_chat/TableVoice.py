# SPDX-License-Identifier: AGPL-3.0-or-later
"""The table GM's own voice, guarded (contract table.voice; the operator, 2026-11-23: prod chat b93b668e
answered an out-of-game question as "Sergeant Horvec: …" and as "Understood. I'll pause here…").

An answer that opens with a speaker's label, or as an assistant, is flagged. The client then asks again
with forbid {reason: "table_voice", note}, which the table GM's prompt reads (forbid_text). The twin of
client/src/lib/tableVoice.ts, held to contract/table-voice-cases.json.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]

VOICE: dict[str, Any] = CONTRACT["table"]["voice"]
# A label's words: capitalised, with apostrophes (straight or curly, \u2019), dots and hyphens.
_LABEL = re.compile(r"^\s*([A-Z][\w'\u2019.-]*(?: [A-Z][\w'\u2019.-]*){0,4})\s*:\s+\S")


# A line's speech tag: a name's label, with "(to someone)" or not. What follows it is speech.
_SPEECH_TAG = re.compile(r"^\s*[A-Z][\w'\u2019.-]*(?: [\w'\u2019.-]+){0,5}\s*(?:\([^)\n]*\))?\s*:\s")
# Quoted speech in a line: double or curly double (to the line's end when left open), and single or curly single (an
# apostrophe inside a word is no close). Checked against 3000 of dev's story lines (2026-12-13): 30 caught, every one
# the model talking to the table, and no story line.
_QUOTED = re.compile(
    r"\"[^\"]*(?:\"|$)|\u201c[^\u201d]*(?:\u201d|$)"
    r"|(?<!\w)['\u2018](?:[^'\u2018\u2019\n]|['\u2019](?=\w))*['\u2019](?!\w)"
)
# A line that ends a quote opened on an earlier line: speech.
_TAIL = re.compile(r"^(?:[^'\u2018\u2019\"\u201c\u201d\n]|['\u2019](?=\w))*['\u2019\"\u201d]\s*$")
# The first person, as the model speaks of itself: I, I'm, I've, I'll, I'd, me, my, myself.
_FIRST = re.compile(r"(?<![\w'\u2019])(?:I(?:['\u2019](?:m|ve|ll|d))?|[Mm]e|[Mm]y|[Mm]yself)(?![\w'\u2019])")


def first_person(answer: str) -> str | None:
    """The first line where the reply speaks as itself: I, me or my outside quoted speech and outside a speech tag's
    line (contract table.voice.$first_person). Story prose is second or third person; None when it stays so."""
    for line in answer.split("\n"):
        if not line.strip() or _SPEECH_TAG.match(line) or _TAIL.match(line):
            continue
        if _FIRST.search(_QUOTED.sub(" ", line)):
            return line.strip()
    return None


# A quotation of two words or more, and what follows it in its line (up to 40 characters).
_QUOTE_AFTER = re.compile(r"[\"\u201c][^\"\u201c\u201d\n]*\s[^\"\u201c\u201d\n]*[\"\u201d]([^\"\u201c\n]{0,40})")


def _answer(text: str) -> str:
    from zephyrex.extensions.ai_chat.Prompt import story_text  # type: ignore[import-not-found]

    return str(story_text(text)).strip()


def table_voice_problem(text: str) -> dict[str, Any] | None:
    """``{kind: "npc", name}`` when the answer opens as a character (a ``Name:`` label other than the GM's
    own), ``{kind: "assistant", name: None}`` when it opens as an assistant, ``{kind: "story", name: None}`` when it
    tells the story with someone in it speaking, else None."""
    answer = _answer(text)
    first = next((line for line in answer.split("\n") if line.strip()), "")
    label = _LABEL.match(first)
    allowed = {str(one).lower() for one in VOICE["allowed_labels"]}
    if label is not None and label.group(1).lower() not in allowed:
        return {"kind": "npc", "name": label.group(1)}
    opening = first.strip().lower()
    if any(opening.startswith(str(word)) for word in VOICE["assistant_openings"]):
        return {"kind": "assistant", "name": None}
    # Someone in the story speaking (contract table.voice.$told): a quotation of two words or more with a speech verb
    # just after it ("Four hours, maybe five," he says).
    verbs = "|".join(re.escape(str(verb)) for verb in VOICE["told_verbs"])
    for quoted in _QUOTE_AFTER.finditer(answer):
        if re.search(rf"\b(?:{verbs})\b", quoted.group(1), re.IGNORECASE):
            return {"kind": "story", "name": None}
    return None


def table_voice_note(problem: Mapping[str, Any]) -> str:
    """What the retry is told: the wrong voice, by name when it was a character."""
    if problem.get("kind") == "npc":
        return str(VOICE["npc_note"]).replace("{{name}}", str(problem.get("name") or "someone"))
    if problem.get("kind") == "story":
        return str(VOICE["told_note"])
    return str(VOICE["assistant_note"])


def story_voice_problem(text: str) -> dict[str, Any] | None:
    """A story turn's voice gone out of the story (live run 4, chat aa050327: "I'll roll for both
    characters … I'll describe their actions next.", credited to "User"): a reply that opens as an
    assistant or as the player's helper, or under a User/Assistant label. A character's ``Name:`` label
    is a story turn's own form, so it is never flagged here."""
    answer = _answer(text)
    first = next((line for line in answer.split("\n") if line.strip()), "")
    label = _LABEL.match(first)
    if label is not None and label.group(1).lower() in {str(one).lower() for one in VOICE["story_labels"]}:
        return {"kind": "assistant", "name": label.group(1)}
    # The words after a name's label too (run99's chaos run: "Austin: I'll narrate what happens next." as the narrator's
    # line, twice, and Ysolde's): an agent's aside under anyone's name is never the story.
    spoken = first[first.index(":") + 1 :] if label is not None else first
    openings = [*VOICE["assistant_openings"], *VOICE["agent_openings"]]
    # After a label only the narrating asides count: "Brakka: I'll roll the barrel" or "Mags: Of course" is speech.
    narrating = [str(word) for word in VOICE["agent_openings"] if "narrat" in str(word)]
    if any(first.strip().lower().startswith(str(word)) for word in openings) or any(
        spoken.strip().lower().startswith(word) for word in narrating
    ):
        return {"kind": "assistant", "name": None}
    # Whatever words it uses, a story turn speaking as itself has stepped out (the operator, 2026-12-13).
    if first_person(answer) is not None:
        return {"kind": "assistant", "name": None}
    return None


def story_voice_note() -> str:
    """What a story turn's retry is told."""
    return str(VOICE["story_note"])
