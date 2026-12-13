# SPDX-License-Identifier: AGPL-3.0-or-later
"""Structured lines (the operator, 2026-11-21): the person's message and the AI's answers, one item per line.
say: ``Name (to Target): "text"`` with an optional manner (``to X, whispers``, ``to everyone, shouts``,
``vox to X``, ``voxcast``); do: ``Name action...``, or ``Name's ...`` for an action of theirs told by its
possessive (``Delphine Halloway's spine stiffens``: its text ``'s spine stiffens``); narrate: ``Narrator: text``;
any other line is narration.

The twin of client/src/features/chat/playerLines.ts, held to contract/player-lines-cases.json.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT, PROMPT  # type: ignore[import-not-found]

PLAYER_LINES: dict[str, Any] = CONTRACT["player_lines"]


def _forms(people: Sequence[Mapping[str, Any]]) -> list[tuple[str, str]]:
    """Each person's name forms, longest first: the full name, each alias whole (how the party sees them unnamed:
    Naming.described_people), and a first name unique among them."""
    firsts: dict[str, int] = {}
    for person in people:
        first = (str(person["name"]).strip().split() or [""])[0].lower()
        firsts[first] = firsts.get(first, 0) + 1
    found: list[tuple[str, str]] = []
    for person in people:
        full = str(person["name"]).strip()
        if not full:
            continue
        found.append((full, str(person["id"])))
        # scen189, 2026-12-12: "The thin dice man (to everyone): ..." in Mags's reply, Tobin Reddle's line, saved as the
        # narrator's.
        aliases = [str(alias).strip() for alias in person.get("aliases") or []]
        found.extend((alias, str(person["id"])) for alias in aliases if alias)
        first = full.split()[0]
        if (
            first != full
            and len(first) >= 3
            and first.lower() not in PLAYER_LINES["articles"]
            and firsts.get(first.lower()) == 1
        ):
            found.append((first, str(person["id"])))
    return sorted(found, key=lambda one: -len(one[0]))


def _named(said: str, people: Sequence[Mapping[str, Any]]) -> str | None:
    return next((id_ for form, id_ in _forms(people) if form.lower() == said.strip().lower()), None)


def _opening(line: str, people: Sequence[Mapping[str, Any]]) -> tuple[str, str] | None:
    for form, id_ in _forms(people):
        if line[: len(form)].lower() != form.lower():
            continue
        rest = line[len(form) :]
        if rest == "" or re.match(r"[\s(:]|['\u2019]s\s", rest):
            return id_, rest
    return None


def _unquote(text: str) -> str:
    """A say line's words without their quotes: only a single quoted span is unquoted; speech with an
    action after it keeps its quotes."""
    trimmed = text.strip()
    return trimmed[1:-1] if re.fullmatch(r"[\"“][^\"“”]*[\"”]", trimmed) else trimmed


def bare_speech(text: str) -> str:
    """A say line's words with any quotes of their own taken off once, so the stored line has exactly one pair (the
    operator, 2026-11-25, chat d219ba90 05:33, "Even more quote mangling": Tamsin Reed's line was stored with two
    pairs at the start and three at the end). Speech with a quote inside it (an action between two quotes) keeps
    them; a single-quoted citation inside it ('business partner reports no recent disputes.') stays as it is."""
    trimmed = text.strip()
    inner = trimmed.strip('"\u201c\u201d').strip()
    return trimmed if re.search('["\u201c\u201d]', inner) else inner


def _target(name: str, people: Sequence[Mapping[str, Any]]) -> str | None:
    return None if name.strip().lower() == PLAYER_LINES["everyone"] else _named(name, people)


def _unnamed(name: str, people: Sequence[Mapping[str, Any]]) -> str | None:
    """A target as written when it names no person (and isn't everyone); None otherwise."""
    if not name.strip() or name.strip().lower() == PLAYER_LINES["everyone"] or _named(name, people) is not None:
        return None
    return name.strip()


def _said(paren: str, people: Sequence[Mapping[str, Any]]) -> tuple[str, str | None, str | None]:
    text = paren.strip()
    if text.lower() == "voxcast":
        return "voxcast", None, None
    if (vox := re.fullmatch(r"vox\s+to\s+(.+)", text, re.IGNORECASE)) is not None:
        return "vox", _target(vox.group(1), people), _unnamed(vox.group(1), people)
    to = re.fullmatch(r"to\s+(.+?)(?:\s*,\s*(\w+))?", text, re.IGNORECASE)
    if to is None:
        return "speak", None, None
    word = (to.group(2) or "").lower()
    manner = next((key for key, verb in PLAYER_LINES["manner_words"].items() if verb == word), "speak")
    return manner, _target(to.group(1), people), _unnamed(to.group(1), people)


def line_speaker(line: str, people: Sequence[Mapping[str, Any]]) -> str | None:
    """Who a line is spoken by, for a live stream's switch; None for the narrator or no one."""
    trimmed = line.strip()
    if trimmed.lower().startswith(f"{PLAYER_LINES['narrator'].lower()}:"):
        return None
    opened = _opening(trimmed, people)
    return opened[0] if opened else None


def _item(
    speaker_id: str | None,
    kind: str,
    manner: str | None,
    target_id: str | None,
    text: str,
    target_name: str | None = None,
) -> dict[str, Any]:
    return {
        "speaker_id": speaker_id,
        "kind": kind,
        "manner": manner,
        "target_id": target_id,
        "target_name": target_name,
        "text": text,
    }


def parse_player_lines(text: str, people: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """A message's items, one per non-blank line."""
    items: list[dict[str, Any]] = []
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        narrator = re.fullmatch(rf"{re.escape(PLAYER_LINES['narrator'])}:\s*(.*)", line, re.IGNORECASE | re.DOTALL)
        if narrator is not None:
            items.append(_item(None, "narrate", None, None, narrator.group(1).strip()))
            continue
        opened = _opening(line, people)
        if opened is None:
            items.append(_item(None, "narrate", None, None, line))
            continue
        id_, rest = opened
        if (say := re.fullmatch(r"\s*\(([^)]*)\)\s*:\s*(.*)", rest, re.DOTALL)) is not None:
            manner, target, target_name = _said(say.group(1), people)
            items.append(_item(id_, "say", manner, target, _unquote(say.group(2)), target_name))
            continue
        if (colon := re.fullmatch(r"\s*:\s*(.*)", rest, re.DOTALL)) is not None:
            items.append(_item(id_, "say", "speak", None, _unquote(colon.group(1))))
            continue
        # A do with its target (the operator: a punch at the hostile was read as at a team mate).
        if (at := re.fullmatch(r"\s*\(at\s+([^)]+)\)\s*(.*)", rest, re.IGNORECASE | re.DOTALL)) is not None:
            whom = at.group(1)
            items.append(_item(id_, "do", None, _target(whom, people), at.group(2).strip(), _unnamed(whom, people)))
            continue
        if (owned := re.fullmatch(r"['\u2019]s\s+(.*)", rest, re.DOTALL)) is not None:
            items.append(_item(id_, "do", None, None, f"'s {owned.group(1).strip()}"))
            continue
        items.append(_item(id_, "do", None, None, rest.strip()))
    return items


_QUOTE = re.compile('["\u201c\u201d]')
_SUBJECT = re.compile(r"^(?:he|she|they|it)\s+", re.IGNORECASE)
_POSSESSIVE = re.compile(r"^(?:his|her|their|its)\s+", re.IGNORECASE)


def with_beats(items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Speech with an action inside it (``"…And because…" He glances back at the portrait. ", things that die…"``)
    split into its speech, the action and the rest of its speech (the operator, 2026-11-25: "Garrows line is mangled":
    stored as one say with a second pair of quotes around it). An action told by its speaker's pronoun is theirs
    ("glances back…", "'s hand…"); any other is the narrator's."""
    out: list[dict[str, Any]] = []
    for item in items:
        text = str(item.get("text") or "").strip()
        if item.get("kind") != "say" or not _QUOTE.search(text.strip('"\u201c\u201d')):
            out.append(dict(item))
            continue
        inner = text[1:] if _QUOTE.match(text) else text
        inner = inner[:-1] if inner and _QUOTE.match(inner[-1]) else inner
        parts = _QUOTE.split(inner)
        if len(parts) % 2 == 0:
            # Unbalanced: nothing to split by.
            out.append(dict(item))
            continue
        for index, part in enumerate(parts):
            piece = part.strip()
            if index % 2 == 0:
                said = piece.lstrip(",;:-\u2014 ").strip()
                if said:
                    out.append({**item, "text": said[0].upper() + said[1:]})
            elif piece:
                if _SUBJECT.match(piece):
                    out.append(
                        {
                            **item,
                            "kind": "do",
                            "target_id": None,
                            "target_name": None,
                            "manner": None,
                            "text": _SUBJECT.sub("", piece),
                        }
                    )
                elif _POSSESSIVE.match(piece):
                    out.append(
                        {
                            **item,
                            "kind": "do",
                            "target_id": None,
                            "target_name": None,
                            "manner": None,
                            "text": "'s " + _POSSESSIVE.sub("", piece),
                        }
                    )
                else:
                    out.append(
                        {
                            **item,
                            "kind": "narrate",
                            "target_id": None,
                            "target_name": None,
                            "manner": None,
                            "text": piece,
                        }
                    )
    return out


def _without_own_name(text: str, who: str) -> str:
    """An action with its speaker's own name (whole, first or last) off its front, as the stored form puts the name
    there itself (build96's Tavern Start: "Brakka Ironmantle Ironmantle, the broad dwarf..." from a "do" of
    "Ironmantle, the broad dwarf...")."""
    parts = who.split()
    for form in sorted({who, *(part for part in parts if len(part) > 2)}, key=len, reverse=True):
        found = re.match(rf"\s*{re.escape(form)}(?=['\u2019,\s])", text)
        if found:
            rest = text[found.end() :]
            return rest if re.match(r"['\u2019]s\s|,\s", rest) else rest.lstrip()
    # Nor a pronoun standing for it (the operator's Missing Merchant, 2026-12-11: "The Barkeep She keeps her grip on
    # ..." from a "do" of "She keeps her grip on ..."): a subject pronoun goes, a possessive joins the name.
    subject = re.match(r"\s*(?:He|She|They|It)\s+(?=[a-z])", text)
    if subject:
        return text[subject.end() :]
    possessive = re.match(r"\s*(?:His|Her|Their|Its)\s+(?=[a-z])", text)
    return f"'s {text[possessive.end() :]}" if possessive else text


def format_player_lines(items: Sequence[Mapping[str, Any]], people: Sequence[Mapping[str, Any]]) -> str:
    """Items as lines again: what parse_player_lines reads back."""
    items = with_beats(items)

    def name(id_: str | None) -> str:
        return next((str(person["name"]).strip() for person in people if person["id"] == id_), "")

    lines: list[str] = []
    for item in items:
        who = name(item["speaker_id"])
        whom = (name(item["target_id"]) if item["target_id"] is not None else "") or (item.get("target_name") or "")
        if item["kind"] == "do" and who:
            item = {**item, "text": _without_own_name(str(item["text"]), who)}
        if item["kind"] == "narrate" or not who:
            lines.append(f"{PLAYER_LINES['narrator']}: {item['text']}")
        elif item["kind"] == "do" and re.match(r"['\u2019]s\s|,\s", str(item["text"])):
            # A possessive, or an aside on the name ("Inspector Mira Kettle, who's been silent..."), joins it.
            lines.append(f"{who}{item['text']}")
        elif item["kind"] == "do":
            lines.append(f"{who} (at {whom}) {item['text']}" if whom else f"{who} {item['text']}")
        else:
            to = whom or PLAYER_LINES["everyone"]
            manner = item.get("manner") or "speak"
            if manner == "voxcast":
                paren = "voxcast"
            elif manner == "vox":
                paren = f"vox to {to}"
            elif manner in ("whisper", "shout"):
                paren = f"to {to}, {PLAYER_LINES['manner_words'][manner]}"
            else:
                paren = f"to {to}"
            lines.append(f'{who} ({paren}): "{bare_speech(str(item["text"]))}"')
    return "\n".join(lines)


def strip_markup(text: str) -> str:
    """A line's text without the narrator's markup, for speech and summaries: screen lines go and their
    contents stay; a palette colour's tags go and its words stay."""
    colours = "|".join(re.escape(colour) for colour in PROMPT["markup"]["colours"])
    screen = re.compile(r"\s*\[(?:screen:[^\]]*|/screen)\]\s*", re.IGNORECASE)
    banner = re.compile(r"\s*\[location:\s*(.+?)\s*\]\s*", re.IGNORECASE)

    # A location banner reads as its place (the operator: a scene's move shown as a banner).
    # `[location: Place | where it is]` reads as its parts joined ("Place, where it is.").
    def joined(found: re.Match[str]) -> str:
        return ", ".join(part.strip() for part in found.group(1).split("|") if part.strip()) + "."

    kept = [
        banner.sub(joined, line) if banner.fullmatch(line) else line
        for line in text.split("\n")
        if not screen.fullmatch(line)
    ]
    return re.sub(rf"\[(?:{colours})\](.*?)\[/(?:{colours})\]", r"\1", "\n".join(kept), flags=re.IGNORECASE | re.DOTALL)


def banners_as_prose(text: str) -> str:
    """A line's location banners as the story model reads them: the place and where it is, as prose ("Harrowgate
    Customs House, Harrowgate."). The banner is the app's mark of a scene change, never words for a model to copy
    (scen198: "Narrator: [location: Harrowgate Customs House | Harrowgate]" closed a voice's turn, and the magistrate
    retold the narration as his speech). Twin of playerLines.ts's bannersAsProse."""
    banner = re.compile(r"\s*\[location:\s*(.+?)\s*\]\s*", re.IGNORECASE)

    def joined(found: re.Match[str]) -> str:
        return ", ".join(part.strip() for part in found.group(1).split("|") if part.strip()) + "."

    return "\n".join(banner.sub(joined, line) if banner.fullmatch(line) else line for line in text.split("\n"))


def banner_place(inner: str) -> str:
    """A banner's place, without where it is (``The Pale Tallow | Transit Levels, Desoleum`` → the first)."""
    return inner.split("|")[0].strip()


def location_line(text: str, locations: Sequence[Mapping[str, Any]]) -> dict[str, str | None] | None:
    """A narration's location banner (its first line ``[location: Place]``), matched to a wiki location by
    name or alias, case aside. None without a banner."""
    first = next((line for line in text.split("\n") if line.strip()), "")
    banner = re.fullmatch(r"\s*\[location:\s*(.+?)\s*\]\s*", first, re.IGNORECASE)
    if banner is None:
        return None
    # `[location: Place | where it is]`: the place is what's matched.
    place = banner_place(banner.group(1))
    said = place.lower()
    found = next(
        (
            location
            for location in locations
            if any(str(name).strip().lower() == said for name in [location["name"], *(location.get("aliases") or [])])
        ),
        None,
    )
    if found is None:
        return {"name": place, "location_id": None}
    return {"name": str(found["name"]), "location_id": str(found["id"])}


def drop_stale_location(text: str, current: Mapping[str, Any] | None) -> str:
    """A narration without any ``[location: X]`` line that doesn't name the seat's current place (by name or
    alias, case aside), checked at save: the banner is server truth (map_step's seat_location)."""
    names = (
        [str(name).strip().lower() for name in [current["name"], *(current.get("aliases") or [])]]
        if current is not None
        else []
    )
    kept = []
    for line in text.split("\n"):
        banner = re.fullmatch(r"\s*\[location:\s*(.+?)\s*\]\s*", line, re.IGNORECASE)
        if banner is None or banner_place(banner.group(1)).lower() in names:
            kept.append(line)
    return re.sub(r"^\n+", "", "\n".join(kept))


def without_banners(text: str) -> str:
    """A reply with any ``[location: …]`` line taken out (the operator, 2026-11-24: "The banner shouldn't be part
    of the narrative stream it should trigger as a result of the GM transitioning scenes in the vtt only")."""
    kept = [line for line in text.split("\n") if not re.fullmatch(r"\s*\[location:\s*.+?\s*\]\s*", line, re.IGNORECASE)]
    return "\n".join(kept).strip("\n")


def without_fences(text: str) -> str:
    """A reply with code-fence and backtick-only lines taken out (the operator's test-play, 2026-11-24: a
    message of nothing but ``` was saved as a character's line)."""
    kept = [line for line in text.split("\n") if not re.fullmatch(r"\s*`{1,}[\w-]*\s*", line)]
    return "\n".join(kept).strip("\n")


def without_headings(text: str) -> str:
    """A reply with its markdown heading lines taken out: a role ("# Narrator", the Tavern Start matrix on dev,
    2026-12-03) or a scene title ("# The Leaning Lantern", "# The Brawl at the Leaning Lantern", build96's Tavern
    Start, saved run into the prose). Where play is, the VTT's banner says."""
    kept = [line for line in text.split("\n") if not re.fullmatch(r"\s*#{1,6}(?:\s.*)?", line)]
    return "\n".join(kept).strip("\n")


def without_narrator_label(text: str) -> str:
    """A reply with the narrator's own label off each line it opens ("Narrator: Mags vaults the bar", build96's
    Tavern Start): the narrator's lines are the narrator's by who saves them."""
    return re.sub(r"(?m)^[ \t]*(?:the\s+)?(?:narrator|gm|game\s+master)[ \t]*:[ \t]*", "", text, flags=re.IGNORECASE)


def without_company_line(text: str) -> str:
    """A reply with the opening's "With you: ..." line taken out: the opening tells who is there once (contract
    opening.with); a narrator that copies it re-lists people who have left (build96's Tavern Start: five times in one
    chat, the half-orc back on the list after walking out)."""
    head = str(CONTRACT["opening"]["with"]).split("{{", 1)[0].strip()
    kept = [line for line in text.split("\n") if not (head and line.strip().startswith(head))]
    return "\n".join(kept).strip("\n")


def without_empty_speech(text: str) -> str:
    """A reply with its bare speech headers taken out: a line that is only "Name (to whom):" says nothing (run98's
    Tavern Start, brakka-narrative: "Corin Ashvale (to Brakka): / Corin Ashvale (to everyone): / Corin Ashvale (to
    everyone): \"This is madness.\"" saved, two empty speech bubbles before the line)."""
    kept = [
        line
        for line in text.split("\n")
        if not re.fullmatch(
            r"\s*[^\s(:][^(:\n]{0,80}\((?:to|at|vox|voxcast)\b[^)\n]*\)\s*:\s*(?:\"\s*\"|\u201c\s*\u201d)?\s*", line
        )
    ]
    return "\n".join(kept).strip("\n")


#: A lone asterisk: one that isn't half of a bold "**".
_LONE_STAR = re.compile(r"(?<!\*)\*(?!\*)")


def _unstarred(line: str) -> str:
    """A line without the roleplay asterisks wrapping it: a pair around the whole line, or a lone one left at either
    end (its partner on another line); emphasis inside the line stays."""
    body = line.strip()
    stars = [found.start() for found in _LONE_STAR.finditer(body)]
    if len(stars) == 2 and stars[0] == 0 and stars[1] == len(body) - 1 and len(body) > 2:
        return body[1:-1].strip()
    if len(stars) % 2 == 1 and stars[-1] == len(body) - 1:
        return body[:-1].rstrip()
    if len(stars) % 2 == 1 and stars[0] == 0:
        return body[1:].lstrip()
    return line


def without_roleplay_asterisks(text: str) -> str:
    """A reply without roleplay asterisks around its lines (chaos-corin on dev, 2026-12-04: "*Ysolde Varrin hasn't
    moved. Ysolde Varrin's knife is out now...*" and "Saffi Lark flinches on the cellar stairs, her bow ribbons
    trembling.*" saved as written): the story's lines are tagged by kind, never by markup. "*grins* Fine." keeps its
    emphasis."""
    return "\n".join(_unstarred(line) for line in text.split("\n"))


#: An underscore pair around a speech tag or a whole sentence: the span ends in a colon or a sentence's end.
_ITALIC_SPAN = re.compile(r"(?<![\w_])_([^_\n]+?[.!?:\u2026])_(?![\w_])")


def without_italic_spans(text: str) -> str:
    """A reply without italics around its tags and sentences (scen186's party-introductions, 2026-12-12:
    "_Brakka Ironmantle (to Fennick Quill):_ "Brakka Ironmantle." _She glances at the half-orc dockhand._" was no
    tag, so the tag was saved as her action and her name as "Brakka Ironmantle Ironmantle."): the story's lines are
    tagged by kind, never by markup. Emphasis on a word ("_never_") stays."""
    return _ITALIC_SPAN.sub(r"\1", text)


def _label_of(line: str) -> str:
    """A line's words without markup and the colon or full stop after them ("**The barrel-armed landlady.**")."""
    return re.sub(r"[\s:.]+$", "", line.strip().strip("*_").strip()).strip("*_").strip()


def without_echoed_labels(text: str) -> str:
    """A reply without a label line that the next line opens on again (chat 44a36f84 on dev, build97, 05:46Z: "...on
    the stone floor. The barrel-armed landlady. The barrel-armed landlady stands at the top of the cellar stairs"
    saved): a role header, bare ("Name:", "Name.") or bold ("**Name**"), over the person's own sentence, which names
    them."""
    lines = text.split("\n")
    kept: list[str] = []
    for at, line in enumerate(lines):
        label = _label_of(line)
        after = next((one for one in lines[at + 1 :] if one.strip()), "")
        opened = after.strip().lstrip("*_").strip()
        words = label.split()
        # A sentence of its own isn't a label ("Rain falls." / "Rain falls harder."; "He sighed." / "He sighed again."):
        # no subject pronoun first, no verb-like word after it (-s, or -ed unhyphenated).
        sentence = bool(words) and (
            words[0].casefold() in {"i", "you", "he", "she", "it", "we", "they"}
            or any(re.fullmatch(r"[a-z]+(?:s|ed)", word) and not word.endswith("'s") for word in words[1:])
        )
        if (
            label
            and not sentence
            and len(words) <= 8
            and not re.search(r"[\"\u201c\u201d!?,;()]", label)
            and opened.casefold().startswith(label.casefold())
            and re.match(r"['\u2019]s\b|[\s,]", opened[len(label) :]) is not None
        ):
            continue
        kept.append(line)
    return "\n".join(_INLINE_ECHO.sub(_unechoed, line) for line in kept).strip("\n")


# A label as a sentence of its own, opening a line or after a sentence, then the same words again: "The watchman. The
# watchman, is making his rounds" (scen184, 2026-12-12: every narration of the run, from its first).
_INLINE_ECHO = re.compile(
    r"(^|(?<=[.!?\u2026]\s))([A-Z][^.!?\n\"\u201c\u201d:;()]{1,60}?)\.[ \t]+\2(,[ \t]*|[ \t]+|(?=['\u2019]s\b))"
)


def _unechoed(found: re.Match[str]) -> str:
    """The label's words once, when they're a label: a sentence of its own ("Rain falls. Rain falls harder.") stays."""
    words = found.group(2).split()
    sentence = words[0].casefold() in {"i", "you", "he", "she", "it", "we", "they"} or any(
        re.fullmatch(r"[a-z]+(?:s|ed)", word) and not word.endswith("'s") for word in words[1:]
    )
    # The comma after the words again is the label's mark ("The half-orc's two mates. The half-orc's two mates, have
    # been watching"): a sentence said again never takes one.
    if sentence and not found.group(3).startswith(","):
        return found.group(0)
    return found.group(1) + found.group(2) + (" " if found.group(3) else "")


#: A model's note to itself or the table, not a line of the story: after an optional speaker header ("Ysolde's
#: Rivermen (to everyone): "), a quote or markup, "Mechanical note:", "OOC:", "GM note:" and the like.
_META_NOTE = re.compile(
    r"^\s*(?:[^:\"\u201c\n]{1,80}:\s*)?[\"\u201c]?[\s_*(\[]*"
    r"(?:(?:mechanical|meta|gm|game[- ]master|system|rules?|author['\u2019]?s?|narrator['\u2019]?s?"
    r"|ooc|out[- ]of[- ]character)\s+note|ooc|out[- ]of[- ]character)\s*:",
    re.IGNORECASE,
)


def _aside(line: str) -> bool:
    """An unlabelled line in an assistant's or an agent's own voice ("I'll continue with the next turn. Let me know
    what you'd like to do!": run100's pell, chat 8a8a8ef6, saved as the narrator's line between two combat turns).
    A labelled line is speech ("Brakka: I'll roll the barrel"), never this."""
    voice = CONTRACT["table"]["voice"]
    # The narrator's own label is no one's speech (without_narrator_label takes it off later).
    said = re.sub(r"^[\s_*\[(]+", "", without_narrator_label(line)).lower()
    if not said:
        return False
    # The opening first: "I need to clarify before proceeding: ..." (run104's chaos) has a colon, but no speaker's name
    # starts with an assistant's opening, so it is never taken for a label.
    openings = [*voice["assistant_openings"], *voice["agent_openings"], *PLAYER_LINES["aside_openings"]]
    return any(said.startswith(str(word)) for word in openings)


def without_meta_notes(text: str) -> str:
    """A reply with a model's out-of-character note taken out (run100's Tavern Start, brannoc: Ysolde's Rivermen
    said "_Mechanical note: Brannoc is not a PC in this story; Ysolde is speaking to Brannoc Two-Fists, who is
    NPC-tagged." aloud), and any line in an assistant's own voice (_aside). OOC never enters the story
    (docs/DESIGN.md, Out-of-character)."""
    return "\n".join(line for line in text.split("\n") if not (_META_NOTE.match(line) or _aside(line))).strip("\n")


# A speaker heading run on after a closing quote or a sentence's end, on the same line: `... cheat?" The half-orc
# dockhand (to Tobin Reddle): "..."` (scen188's arrival-duck, 2026-12-12: two headings on one line, saved as narration).
_RUN_ON_HEAD = re.compile(
    r"(?<=[\"\u201d.!?])[ \t]+(?=[A-Z][\w'\u2019-]*(?: [\w'\u2019-]+){0,5} \((?:to|vox to) [^()\n]{1,60}\):)"
)


def heads_on_own_lines(text: str) -> str:
    """Each speaker heading run on after a closing quote or a sentence's end starts its own line, so the line reads as
    that speaker's (scen188's arrival-duck, 2026-12-12)."""
    return _RUN_ON_HEAD.sub("\n", text)


def meta_lines(text: str) -> list[str]:
    """The lines without_meta_notes takes out: a model's out-of-character note, or a line in an assistant's voice."""
    return [line.strip() for line in text.split("\n") if line.strip() and (_META_NOTE.match(line) or _aside(line))]


def company_lines(text: str) -> list[str]:
    """The lines without_company_line takes out: a copy of the opening's "With you: ..." line."""
    head = str(CONTRACT["opening"]["with"]).split("{{", 1)[0].strip()
    return [line.strip() for line in text.split("\n") if head and line.strip().startswith(head)]


def story_form(text: str) -> str:
    """A reply's own form read, its words all kept (the operator, 2026-12-13: nothing a model writes is dropped on its
    own): no location banner, no code fence, no heading, no narrator's label, no bare speech header, no roleplay
    asterisks around a line or italics around a tag. Its out-of-character notes and a copied company line stay in it,
    flagged (OutputFlags), and out of what the story model reads (Prompt.py's _story_only, story_reply)."""
    return without_empty_speech(
        without_narrator_label(
            without_echoed_labels(
                without_headings(
                    without_fences(
                        without_banners(without_roleplay_asterisks(without_italic_spans(heads_on_own_lines(text))))
                    )
                )
            )
        )
    )


def story_reply(text: str) -> str:
    """A reply as the story keeps it: no location banner, no code fence, no heading, no narrator's label, no copy of
    the opening's company line, no bare speech header, no roleplay asterisks around a line or italics around a tag or a
    sentence, no role label over a line
    that names them again, no model's out-of-character note."""
    return without_empty_speech(
        without_company_line(
            without_narrator_label(
                without_echoed_labels(
                    without_headings(
                        without_fences(
                            without_banners(
                                without_meta_notes(
                                    without_roleplay_asterisks(without_italic_spans(heads_on_own_lines(text)))
                                )
                            )
                        )
                    )
                )
            )
        )
    )
