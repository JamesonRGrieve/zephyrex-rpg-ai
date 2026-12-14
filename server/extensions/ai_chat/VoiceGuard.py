# SPDX-License-Identifier: AGPL-3.0-or-later
"""The narrator's interludes and the free-text check (the operator, 2026-11-21): the narrator may voice
any cast member but the person's seat, only in an interlude (a line ``@@Name``, their words and actions,
then ``@@Narrator``). narrate_segments splits a narration into its parts, the seat's name cutting it
there; speaks_for and stranger_in are text matches, no model call.

The twin of client/src/features/chat/voiceGuard.ts, held to contract/voice-guard-cases.json.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai.Echo import echo_ratio, echoes
from zephyrex.extensions.ai.Echo import words as echo_words
from zephyrex.extensions.ai_character.Contract import CONTRACT, PROMPT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.PlayerLines import line_speaker  # type: ignore[import-not-found]

VOICE_GUARD: dict[str, Any] = CONTRACT["voice_guard"]
PLAYER_LINES: dict[str, Any] = CONTRACT["player_lines"]
# The seat, among the people a line may open with.
_SEAT = "\u0000seat"
# A name as the narrator writes an unnamed NPC's: "The Barkeep", "Captain Rho", "Old Tom".
_NAMEISH = re.compile(r"(?:(?:The|A|An)\s+)?[A-Z][A-Za-z'-]*(?:\s+(?:of\s+|the\s+)?[A-Z][A-Za-z'-]*){0,3}")
# A say line's speaker and its parenthesis: `X (to Y): ...`, `X (vox to Y): ...`, `X (voxcast): ...`.
_SAY_FORM = re.compile(r"([^:(\n\"“*]{1,40}?)\s*\((?:to\b|vox\b|voxcast)[^)]*\)\s*:", re.IGNORECASE)
# A speaker with stage business: `The Barkeep (emerging from behind the bar with a broom): …`.
_STAGED = re.compile(r"([^:(\n\"“*]{1,40}?)\s*\(((?!\s*(?:to|vox|voxcast|at)\b)[^)]*)\)\s*:\s*(.*)$", re.IGNORECASE)
_SENTENCE = re.compile(r"[^.!?]*(?:[.!?]+[\"”’']?(?=\s|$))?")  # noqa: RUF001


def _word(text: str, needle: str) -> bool:
    return bool(needle) and re.search(rf"(?<![^\W_]){re.escape(needle)}(?![^\W_])", text, re.IGNORECASE) is not None


def _forms(name: str) -> list[str]:
    full = name.strip()
    first = full.split()[0] if full.split() else ""
    # A title's article is no name: "The Acolyte" is never "The".
    usable = len(first) >= 3 and first != full and first.lower() not in ("the", "a", "an")
    return [form for form in [full, *([first] if usable else [])] if form]


def _is_named(said: str, name: str) -> bool:
    return any(form.lower() == said.strip().lower() for form in _forms(name))


def _head_noun(line: str) -> str:
    """A one-line's head noun: its first word that isn't small or a stop word ("A thief with..." -> thief)."""
    for one in re.split(r"[^\w']+", line.lower()):
        if len(one) >= int(VOICE_GUARD["min_word"]) and one not in VOICE_GUARD["stop_words"] and "_" not in one:
            return one
    return ""


def _mention_at(text: str, member: Mapping[str, Any]) -> int:
    """Where a paragraph first mentions a member: by name, first name, or "the <head noun>"; -1 if never."""
    found = [
        match.start()
        for form in _forms(str(member["name"]))
        if (match := re.search(rf"(?<![^\W_]){re.escape(form)}(?![^\W_])", text, re.IGNORECASE)) is not None
    ]
    head = _head_noun(str(member.get("line") or ""))
    if head and (match := re.search(rf"(?<![^\W_])the\s+{re.escape(head)}(?![^\W_])", text, re.IGNORECASE)):
        found.append(match.start())
    return min(found) if found else -1


def _attributed(line: str, cast: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The fallback when the narrator writes a cast member in prose (the play-test): see voiceGuard.ts."""
    found = _sentences(line)
    quoted = [_quotes(sentence) for _at, sentence in found]
    if True not in quoted:
        return None
    first = quoted.index(True)
    last = len(quoted) - 1 - quoted[::-1].index(True)
    # "...?' she hisses." belongs with the speech it attributes.
    while last + 1 < len(found) and found[last + 1][1][:1].islower():
        last += 1
    end = found[last][0] + len(found[last][1])
    reach = line[:end]
    named = sorted(((at, member) for member in cast if (at := _mention_at(reach, member)) >= 0), key=lambda one: one[0])
    if not named:
        return None
    mention, member = named[0]
    covering = next((index for index, (at, sentence) in enumerate(found) if at + len(sentence) > mention), first)
    start = found[min(first, covering)][0]
    return {"before": line[:start], "id": str(member["id"]), "body": line[start:end], "after": line[end:]}


def narrate_segments(text: str, cast: Sequence[Mapping[str, Any]], seat: str) -> list[dict[str, Any]]:
    """A narration's parts in order: the narrator's and each interlude's, the seat's name cutting it there."""
    parts: list[dict[str, Any]] = []

    def push(who: str | None, line: str, name: str | None = None) -> None:
        if parts and parts[-1]["speaker_id"] == who and parts[-1]["speaker_name"] == name:
            parts[-1]["lines"].append(line)
        else:
            parts.append({"speaker_id": who, "speaker_name": name, "lines": [line]})

    def stranger(said: str) -> str | None:
        # Someone the narrator voices who isn't a person yet (the play-test's barkeep): not the narrator.
        name = said.strip()
        return name if _NAMEISH.fullmatch(name) and name.lower() != str(PLAYER_LINES["narrator"]).lower() else None

    def leads(line: str, name: str) -> bool:
        return any(re.match(rf"\*\s*{re.escape(form)}(?![^\W_])", line, re.IGNORECASE) for form in _forms(name))

    def is_seat(said: str) -> bool:
        return bool(seat.strip()) and _is_named(said, seat)

    def member_of(said: str) -> str | None:
        return next((str(member["id"]) for member in cast if _is_named(said, str(member["name"]))), None)

    speaker: str | None = None
    mark = str(PROMPT["interlude_mark"])
    for line in text.split("\n"):
        trimmed = line.strip()
        if trimmed.startswith(mark):
            said = trimmed[len(mark) :].strip()
            if is_seat(said):
                break
            speaker = member_of(said)
            continue
        # Structured lines (PlayerLines.py): "Narrator: ..." is the narrator's; a line opening with a cast
        # member's name is theirs; one opening with the seat's cuts the narration there.
        narrated = re.match(rf"{re.escape(PLAYER_LINES['narrator'])}:\s*", trimmed, re.IGNORECASE)
        if narrated is not None:
            push(None, trimmed[narrated.end() :])
            continue
        # The play-test: a line in a cast member's name ("The Acolyte: ..." or "*The Acolyte ...") is theirs
        # too, for that line; the seat's name cuts the narration there.
        # Stage business in the parenthesis is that speaker's action, on its own line before their words.
        staged = _STAGED.match(trimmed)
        plain = re.match(r"([^:\n]{1,60}):\s*(.*)$", trimmed)
        tag: tuple[str, str] | None = (
            (staged.group(1).strip(), staged.group(3))
            if staged is not None
            else (plain.group(1), plain.group(2))
            if plain is not None
            else None
        )
        business = (
            f"{staged.group(1).strip()} {re.sub(r'[.!?]?$', '.', staged.group(2).strip(), count=1)}"
            if staged is not None
            else ""
        )
        if tag is not None and (is_seat(tag[0]) or member_of(tag[0]) is not None):
            if is_seat(tag[0]):
                break
            if business:
                push(member_of(tag[0]), business)
            push(member_of(tag[0]), tag[1])
            continue
        if tag is not None and stranger(tag[0]) is not None:
            if business:
                push(None, business, stranger(tag[0]))
            push(None, tag[1], stranger(tag[0]))
            continue
        if trimmed.startswith("*"):
            if seat.strip() and leads(trimmed, seat):
                break
            actor = next((str(member["id"]) for member in cast if leads(trimmed, str(member["name"]))), None)
            if actor is not None:
                push(actor, line)
                continue
        opener = line_speaker(trimmed, [*cast, *([{"id": _SEAT, "name": seat}] if seat.strip() else [])])
        if opener == _SEAT:
            break
        if opener is not None:
            push(opener, line)
            continue
        sayer = _SAY_FORM.match(trimmed)
        if sayer is not None and stranger(sayer.group(1)) is not None:
            push(None, line, stranger(sayer.group(1)))
            continue
        if speaker is None and (split := _attributed(line, cast)) is not None:
            if split["before"].strip():
                push(None, split["before"])
            push(split["id"], split["body"])
            if split["after"].strip():
                push(None, split["after"])
            continue
        push(speaker, line)
    segments: list[dict[str, Any]] = []
    for part in parts:
        body = "\n".join(part["lines"]).strip()
        if not body:
            continue
        last = segments[-1] if segments else None
        who = (part["speaker_id"], part["speaker_name"])
        if last is not None and (last["speaker_id"], last["speaker_name"]) == who:
            last["text"] = f"{last['text']}\n\n{body}"
        else:
            segments.append({"speaker_id": part["speaker_id"], "speaker_name": part["speaker_name"], "text": body})
    return segments


def _sentences(text: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    offset = 0
    for line in text.split("\n"):
        for match in _SENTENCE.finditer(line):
            body = match.group(0).strip()
            if body:
                found.append((offset + match.start() + len(match.group(0)) - len(match.group(0).lstrip()), body))
        offset += len(line) + 1
    return found


def _quotes(sentence: str) -> bool:
    return re.search(r"[\"“”‘’]|(^|\s)'", sentence) is not None  # noqa: RUF001


def _names(sentence: str, ref: Mapping[str, str]) -> bool:
    if any(_word(sentence, form) for form in _forms(ref["name"])):
        return True
    words = list(
        dict.fromkeys(
            one
            for one in re.split(r"[^\w']+", ref["line"].lower())
            if len(one) >= int(VOICE_GUARD["min_word"]) and one not in VOICE_GUARD["stop_words"] and "_" not in one
        )
    )
    return sum(1 for one in words if _word(sentence, one)) >= int(VOICE_GUARD["descriptor_words"])


def speaks_for(text: str, refs: Sequence[Mapping[str, str]]) -> dict[str, Any] | None:
    """The first sentence that quotes dialogue and names one of ``refs`` (the seat), with where to cut."""
    found = _sentences(text)
    for index, (at, sentence) in enumerate(found):
        if not any(_names(sentence, ref) for ref in refs):
            continue
        if _quotes(sentence):
            return {"at": at, "span": sentence}
        if index + 1 < len(found) and re.match(r"[\"“‘']", found[index + 1][1]):  # noqa: RUF001
            return {"at": at, "span": f"{sentence} {found[index + 1][1]}"}
    return None


def stranger_in(text: str) -> dict[str, Any] | None:
    """The first sentence where a party voice treats someone as a stranger."""
    for at, sentence in _sentences(text):
        if any(phrase in sentence.lower() for phrase in VOICE_GUARD["stranger_phrases"]):
            return {"at": at, "span": sentence}
    return None


def meta_break(text: str) -> dict[str, Any] | None:
    """The first sentence that breaks character (an apology, "let me continue", the narrative...)."""
    for at, sentence in _sentences(text):
        if any(phrase in sentence.lower() for phrase in VOICE_GUARD["meta_phrases"]):
            return {"at": at, "span": sentence}
    return None


def _closes(text: str, mark: str) -> bool:
    return text.endswith(mark) and len(text.split(mark)) % 2 == 1


def complete_text(text: str) -> str:
    """A reply trimmed back to its last complete sentence or line; whole when it ends complete, '' when
    nothing in it is."""
    trimmed = text.rstrip()
    if not trimmed:
        return ""
    if re.search(r"[.!?…][\"”’'*)\]]*$", trimmed) or _closes(trimmed, "*") or _closes(trimmed, '"'):  # noqa: RUF001
        return trimmed
    end = -1
    for match in re.finditer(r"[.!?…][\"”’'*)\]]*(?=\s)", trimmed):  # noqa: RUF001
        end = match.end()
    cut = max(end, trimmed.rfind("\n"))
    return "" if cut <= 0 else trimmed[:cut].rstrip()


def plain_dashes(text: str) -> str:
    """A reply without em dashes, no model call: one that breaks a line off becomes an ellipsis, one
    before a new sentence a full stop, any other a comma; "--" counts as one too."""
    text = re.sub(r"[ \t]*(?:—|--)(?=[\"”’'*)]|[ \t]*(?:\n|$))", "...", text)  # noqa: RUF001
    text = re.sub(r"[ \t]*(?:—|--)[ \t]*(?=[\"“‘']?[A-Z])", ". ", text)  # noqa: RUF001
    return re.sub(r"[ \t]*(?:—|--)[ \t]*", ", ", text)


def voice_seat_cut(text: str, seat: str) -> str:
    """Someone else's reply up to the first line that is the seat's: a line headed with the seat's name ("Fennick Quill
    (to everyone): ...", "Fennick Quill: ...") or one that opens on what the seat does ("Fennick Quill retrieves his
    lockpicks"), or a line in another's name whose quotation does. scen191, 2026-12-12: the watchman's, Maelis's and
    the Magistrate's turns came back as Fennick's lines and were saved as theirs, and the watchman rolled to pick the
    office lock. A line spoken to the seat ("Fennick
    Quill, look") and one about what is theirs ("Fennick Quill's hands") are not the seat's."""
    if not seat.strip():
        return text
    name = re.escape(seat.strip())
    # Or a line in another's name whose words only tell what the seat does (the Magistrate's "Fennick Quill works the
    # picks with practiced precision").
    own = re.compile(
        rf"^\s*[\"'\u201c]?{name}(?:\s*\([^)\n]*\))?\s*:|^\s*[\"'\u201c]?{name}\s+[a-z]"
        rf"|^[^:\"\n]{{1,80}}?:\s*[\"\u201c]{name}\s+[a-z]"
    )
    kept: list[str] = []
    for line in text.split("\n"):
        if own.match(line):
            break
        kept.append(line)
    return "\n".join(kept)


def seat_cut(text: str, seat: str, kept: Collection[str] = ()) -> str:
    """A narration cut before its first sentence that acts or speaks for the person's seat: one whose subject is the
    seat (its name, its first name, or "you") followed by a verb other than one of perceiving, at its start or after
    as, while, when, once, after, before or until; or one that opens with the seat's speech tag ("Fennick Quill:").
    A sentence in `kept` is passed: the decision model read it as only the seat's own declared action told (contract
    voice_guard.seat_declared; the operator's Missing Merchant, 2026-12-13: "Sprints through the door" answered "as
    you spill out into the street" and was flagged as narrating what Quentin chose). The seat's speech never is."""
    for at, sentence, tagged in _seat_hits(text, seat):
        if not tagged and sentence.strip() in kept:
            continue
        return text[:at].rstrip()
    return text


def seat_hits(text: str, seat: str) -> list[str]:
    """Every sentence seat_cut would cut at that tells what the seat does (its speech tag's never asked about)."""
    return [sentence.strip() for _, sentence, tagged in _seat_hits(text, seat) if not tagged]


def _seat_hits(text: str, seat: str) -> list[tuple[int, str, bool]]:
    """seat_cut's sentences: where each starts, the sentence, and whether it is the seat's speech tag."""
    if not seat.strip():
        return []
    names = sorted([*_forms(seat), "you"], key=lambda name: -len(name))
    narrator = re.escape(PLAYER_LINES["narrator"])
    alternatives = "|".join(re.escape(name) for name in names)
    subject = re.compile(
        rf"(?:{narrator}:\s*)?[\"“*]?(?:{alternatives})\s+([^\W\d_][\w']*)",
        re.IGNORECASE,
    )
    # The seat acting inside a clause too (the operator's Missing Merchant, 2026-12-11: "The fog swallows the Halloway
    # house as you descend the front steps." walked the party out of the scene).
    clause = re.compile(
        rf"\b(?:as|while|when|once|after|before|until)\s+(?:{alternatives})\s+([^\W\d_][\w']*)", re.IGNORECASE
    )
    # The seat's own speech, tagged as the cast's is ("Fennick Quill (to everyone): "Locked things are my specialty."",
    # scen185's Tavern Start, 2026-12-12): the narrator speaking for them.
    tagged = re.compile(rf"(?:{narrator}:\s*)?(?:{alternatives})\s*(?:\([^)]*\))?\s*:", re.IGNORECASE)
    hits: list[tuple[int, str, bool]] = []
    for at, sentence in _sentences(text):
        if tagged.match(sentence):
            hits.append((at, sentence, True))
            continue
        opening = subject.match(sentence)
        hit = opening or clause.search(sentence)
        if hit is None:
            continue
        verb = hit.group(1)
        if verb.lower() in VOICE_GUARD["seat_perception"] or not verb[:1].islower():
            continue
        # Inside a clause, the party arriving where the seat's own line went is timing (contract $seat_arrival).
        if opening is None and verb.lower() in VOICE_GUARD["seat_arrival"]:
            continue
        hits.append((at, sentence, False))
    return hits


def _trigram_count(text: str) -> int:
    """How many different word trigrams the text has, as the framework's echo guard reads words (Echo.words)."""
    found = echo_words(text)
    return len({(found[index], found[index + 1], found[index + 2]) for index in range(len(found) - 2)})


def _bare(text: str) -> str:
    """Words alone, lower case, one space apart: what "said word for word" compares."""
    return " ".join(word for word in re.findall(r"[\w']+", text.lower()) if "_" not in word)


def _hold_form(paragraph: str) -> bool:
    """Whether a paragraph is only the VTT's own hold line ("Ysolde Varrin holds."), its markup aside: the rules'
    result, never anyone's words, told or not (scen106's seat-switch, 2026-12-09: Ysolde's and Delia's replies were
    just that, saved in character, and one was read as a new fight)."""
    ending = str(CONTRACT["combat_turn"]["hold_told"])
    said = re.sub(r"[_*]", "", paragraph).strip()
    # A named person only ("The rope holds." is the story's): each word capitalised, as the VTT writes a name.
    name = r"[A-Z][\w'\u2019-]*"
    return said.endswith(ending) and bool(re.fullmatch(rf"{name}(?:\s+(?:{name}|of|the))*", said[: -len(ending)]))


def _restates(paragraph: str, told: Sequence[str]) -> bool:
    """Whether a paragraph is only a line the turn was told, word for word, its markup aside: the line alone, after a
    label of its own words ("Sister Maelis Varn _Sister Maelis Varn holds._"), or after a "Name:" label."""
    said = _bare(re.sub(r"[_*]", " ", paragraph))
    # Or after a speaker's label of any words ("The wet-cloaked rivermen: Three of Ysolde's smugglers, ..." with their
    # cast description whole: scen188, 2026-12-12).
    label = re.match(r"\s*[^:\n]{1,60}:\s+", paragraph)
    unlabelled = _bare(re.sub(r"[_*]", " ", paragraph[label.end() :])) if label else ""
    for line in told:
        words = _bare(re.sub(r"[_*]", " ", line))
        if not words or not said:
            continue
        if said == words or (unlabelled and unlabelled == words):
            return True
        if said.endswith(f" {words}") and set(said[: -len(words) - 1].split()) <= set(words.split()):
            return True
    return False


def replay_of(text: str, earlier: Sequence[str], told: Sequence[str] = ()) -> dict[str, Any] | None:
    """What a reply retells of the story so far (the operator, 2026-11-22), no model call: a paragraph
    mostly in the last window_chars of story by word trigrams, or a quoted line said word for word
    before. Every span, for one regeneration (forbid.spans); ``at`` and ``span`` are the first.

    ``told``: lines the turn was given that are no one's to say (the VTT's results, each person's line in the cast), of
    any length, restated whole (run100's chaos-corin, chat c4db49d3: "Sister Maelis Varn _Sister Maelis Varn holds._"
    after the VTT's "Sister Maelis Varn holds.", and the landlady's cast line saved as her speech)."""
    replay = VOICE_GUARD["replay"]
    kept: list[str] = []
    size = 0
    for line in reversed(list(earlier)):
        if size >= int(replay["window_chars"]):
            break
        kept.insert(0, line)
        size += len(line) + 1
    story = "\n".join(kept)
    spoken = f" {_bare(story)} "
    found: list[tuple[int, str]] = []
    offset = 0
    for line in text.split("\n"):
        paragraph = line.strip()
        # The framework's echo guard (zephyrex.extensions.ai.Echo, server-framework 332afc3c): one tokenizer for both
        # editions.
        if (
            (
                _trigram_count(paragraph) >= int(replay["min_trigrams"])
                and echo_ratio(paragraph, story) >= float(replay["threshold"])
            )
            or _restates(paragraph, told)
            or _hold_form(paragraph)
        ):
            found.append((offset + line.find(paragraph), paragraph))
        else:
            for quote in re.finditer(r'["\u201c]([^"\u201d]+)["\u201d]', line):
                words = _bare(quote.group(1))
                if len(words.split(" ")) >= int(replay["quote_words"]) and f" {words} " in spoken:
                    found.append((offset + quote.start(), quote.group(1).strip()))
        offset += len(line) + 1
    if not found:
        return None
    return {"at": found[0][0], "span": found[0][1], "spans": [span for _at, span in found]}


def _repeat_cut(text: str) -> int:
    """Where a looping stream stops: the line break before a whole line that says one of the reply's own lines again,
    word for word, once that line is complete; -1 while none does (scen177's goblin-ambush, 2026-12-11)."""
    seen: set[str] = set()
    start = 0
    for end in (match.start() for match in re.finditer(r"\n", text)):
        said = _bare(re.sub(r"[_*]", " ", text[start:end]))
        if said and len(said.split(" ")) >= int(VOICE_GUARD["runaway"]["repeat_words"]):
            if said in seen:
                return max(start - 1, 0)
            seen.add(said)
        start = end + 1
    return -1


def repeat_cut(text: str) -> int:
    """Where a looping stream stops (_repeat_cut), for the flag that says so: -1 while none does."""
    return _repeat_cut(text)


def paragraph_cut(text: str) -> int:
    """Where a runaway story stream stops: the blank line ending the runaway paragraphs-th paragraph, once
    anything follows it, or the break before a line the reply says again word for word, whichever comes first;
    never mid-sentence; -1 while within the limit."""
    count = 0
    cut = -1
    start = 0
    voiced = re.compile(str(VOICE_GUARD["runaway"]["voiced_line"]))
    for gap in re.finditer(r"\n[ \t]*\n\s*", text):
        paragraph, start = text[start : gap.start()].strip(), gap.end()
        if not text[: gap.start()].strip():
            continue
        # A voiced line is the format's, never the story running on (contract voice_guard.runaway.$voiced_line).
        if not voiced.match(paragraph):
            count += 1
        if count >= int(VOICE_GUARD["runaway"]["paragraphs"]) and gap.end() < len(text):
            cut = gap.start()
            break
    repeat = _repeat_cut(text)
    return repeat if repeat >= 0 and (cut < 0 or repeat < cut) else cut


def echo_of(text: str, line: str) -> bool:
    """Whether a reply's text only echoes the person's latest line: echo_overlap or more of its word
    trigrams are the line's (the framework's echo guard)."""
    return echoes(text, [line], float(CONTRACT["structured"]["echo_overlap"]))


_ROLL_LABEL = (
    r"(?:[\w'\u2019.-]+ )*[\w'\u2019.-]+: [A-Z][\w' ]*?(?: \([a-z ]+\))?(?:, with (?:advantage|disadvantage))?\."
)
_ROLL_RESULT = r"Rolled \d+(?: \(\d+ on the die\))? against \d+: (?:succeeds|fails)[^.\n]*\."
# The stakes said before the dice (features/chat/rollStakes.ts stakesLine).
_STAKES = r"[^\n]*? tries to [^\n]*?: [^\n]*?\. Success(?: \(\d+ or more\))?: [^\n]*? Failure: [^\n]*"
# An attack's outcomes said before its roll (features/chat/combat.ts attackStakesLine).
# A grapple or shove is used on someone, never cast (combat.ts attackStakesLine, scen203).
_ATTACK_STAKES = r"[^\n]*? (?:attacks [^\n]*? with|casts [^\n]*? at|uses [^\n]*? on) [^\n]*?\. To (?:hit|save): [^\n]*"
# A label alone only with its difficulty: "Bram: Fine." is a line of the story.
_ROLL_LABEL_ALONE = (
    r"(?:[\w'\u2019.-]+ )*[\w'\u2019.-]+: [A-Z][\w' ]*? \([a-z ]+\)(?:, with (?:advantage|disadvantage))?\."
)
# The combat round's own line (features/chat/combat.ts: "X holds." and waitingLine), which scen190's watchman said as
# his own line, 2026-12-12: "The Quay Watchman holds. Fennick Quill has not acted yet this round."
_ROUND = r"(?:[^\n.]+? holds\.\s*)?[^\n.]+? has not acted yet this round\."
# The stakes split into parts, each its own line (scen198's Mags Thornbury: "[Roll] Fennick Quill tries to scramble
# away ...: Athletics (medium), DC 15.", then "Success (15 or more): ..." and "Failure: ..." as three lines of hers).
_STAKES_PART = (
    r"(?:[^\n]*? tries to [^\n]*?: [A-Z][\w' ]*?(?: \([a-z -]+\))?(?:, with (?:advantage|disadvantage))?, DC \d+\."
    r"|(?:Success(?: \(\d+ or more\))?|Failure|A natural (?:1|20)|A roll of (?:1|100)): [^\n]*)"
)
# Said under a speaker's name, in quotes, as a structured line ("Mags Thornbury (to everyone): \"Failure: ...\"").
_SAID = r"(?:[^\n:\"]+?(?: \([^)\n]*\))?: )?\"?"
_ROLL_ECHO = re.compile(
    # A roll line read back marked as the table's (contract prompt.$roll_mark) may come back with its mark.
    rf"\s*{_SAID}(?:\[Roll\]\s*)?(?:{_ROLL_LABEL}\s*{_ROLL_RESULT}|{_ROLL_LABEL_ALONE}|{_ROLL_RESULT}|{_STAKES}"
    rf"|{_STAKES_PART}|{_ATTACK_STAKES}|{_ROUND})"
    rf"(?: As stated: [^\n]*)?\"?\s*"
)


def roll_echo(text: str) -> bool:
    """Whether a beat only repeats a roll line, whole or split ("Mira Kettle: Intelligence (medium)." and "Rolled 15
    (13 on the die) against 15: succeeds."): the roll line is the system's, on the roll channel, never the story's (the
    operator's Missing Merchant, 2026-12-11: four roll lines saved as narration and a character's line)."""
    return bool(text.strip()) and _ROLL_ECHO.fullmatch(text) is not None


_MARK = re.compile(r"^[ \t]*\[Roll\][ \t]*", re.MULTILINE)


def unmarked(text: str) -> str:
    """The text without the table's mark (contract prompt.roll_mark) at a line's start: a model copies it onto lines of
    its own (scen195, 2026-12-13: "[Roll] The half-orc dockhand (to Sister Maelis Varn): ..."). Twin of voiceGuard.ts's
    unmarked."""
    return _MARK.sub("", text)


def without_table_lines(text: str) -> str:
    """A story line's text without the table's own words: the roll mark off, and every line that only repeats a roll,
    its stated outcomes or the round's hold line dropped. The store's rule for every character and narrator line
    (ChatMessageManager), whichever path wrote it (the operator, 2026-12-13: "You were supposed to structure the code
    and decisions so that this type of thing was impossible", after "[Roll] Inspector Mira Kettle: Persuasion ..." was
    saved as the Barkeep's line through a path that had no filter of its own)."""
    return "\n".join(line for line in unmarked(text).split("\n") if not (line.strip() and roll_echo(line))).strip()


def without_instruction_lines(text: str) -> str:
    """A story's text without a line that only repeats one of the prompt's instructions (instruction_echo) or a roll
    line (roll_echo): the operator's Missing Merchant, 2026-12-11, saved "[Write the next reply only as Narrator.]"
    (the group nudge) and "Quentin Ashford: Deception (medium). Rolled 12 (10 on the die) against 15: fails." as the
    narration."""
    return "\n".join(
        line
        for line in unmarked(text).split("\n")
        if not (line.strip() and (instruction_echo(line) or roll_echo(line)))
    )


def instruction_echo(text: str) -> bool:
    """Whether a beat only repeats one of the prompt's own instructions (contract structured.$instruction_echo):
    echo_overlap or more of its word trigrams are an instruction's, its placeholders left out (the framework's echo
    guard leaves {{placeholder}} spans out itself)."""
    sources = [str(PROMPT.get(key) or "") for key in CONTRACT["structured"]["instruction_echo"]]
    return echoes(text, sources, float(CONTRACT["structured"]["echo_overlap"]))
