# SPDX-License-Identifier: AGPL-3.0-or-later
"""Structure without trusting the narrator (the operator, 2026-11-23; contract reformat): the narrator's
finished prose rewritten by a small model as items whose speaker and target can only be someone present,
so who says and who does is a constrained model's call, never a pattern's.

The items are the structured turn's (Structured.py), read into runs by its structured_runs.
"""

from __future__ import annotations

import difflib
import json
import re
from collections.abc import Mapping, Sequence
from difflib import SequenceMatcher
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.ActionLines import (  # type: ignore[import-not-found]
    antecedent,
    pronoun_of,
    short_names,
)
from zephyrex.extensions.ai_chat.Structured import STRUCTURED, turn_schema  # type: ignore[import-not-found]

REFORMAT: dict[str, Any] = CONTRACT["reformat"]


def reformat_schema(names: Sequence[str]) -> dict[str, Any]:
    """The structured turn's schema with speaker and target limited to the people present (or null)."""
    schema: dict[str, Any] = turn_schema()
    item = schema["properties"]["items"]["items"]
    who: dict[str, Any] = {"type": ["string", "null"], "enum": [*dict.fromkeys(names), None]}
    # Anyone not listed is a speaker the model can name outright, saved as narration (the operator, 2026-11-26: "It's
    # confused brakka with the orc": with only names or null, an unnamed stranger's beats went to the nearest name).
    item["properties"]["speaker"] = {
        "type": ["string", "null"],
        "enum": [*dict.fromkeys(names), str(REFORMAT["unlisted"]), None],
        "description": STRUCTURED["descriptions"]["speaker"],
    }
    item["properties"]["target"] = {**who, "description": STRUCTURED["descriptions"]["target"]}
    return schema


#: A part of the prose that is speech: a quotation, its marks included (a quote left open runs to the paragraph's end).
_QUOTED_PART = re.compile(r"[\"\u201c][^\"\u201d\n]*[\"\u201d]?")
#: Where a sentence ends outside a quotation.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?\u2026])\s+(?=\S)")


def prose_parts(prose: str) -> list[dict[str, Any]]:
    """The prose cut into the parts the formatter labels, in order: each quotation is a part, and the text around them
    is cut into sentences. Each part keeps its paragraph's number, so narration of one paragraph joins again. A part
    with no letters in it (a stray comma between two quotes) is no part."""
    parts: list[dict[str, Any]] = []
    for paragraph_at, paragraph in enumerate(one for one in re.split(r"\n\s*\n|\n", prose) if one.strip()):
        cursor = 0
        pieces: list[tuple[str, bool]] = []
        for quote in _QUOTED_PART.finditer(paragraph):
            pieces.append((paragraph[cursor : quote.start()], False))
            pieces.append((quote.group(0), True))
            cursor = quote.end()
        pieces.append((paragraph[cursor:], False))
        for text, quoted in pieces:
            for piece in [text] if quoted else _SENTENCE_BREAK.split(text):
                piece = piece.strip()
                if re.search(r"[A-Za-z\u00c0-\u024f]", piece):
                    parts.append({"text": piece, "quoted": quoted, "paragraph": paragraph_at})
    return parts


def without_name_scraps(parts: Sequence[Mapping[str, Any]], names: Sequence[str]) -> list[dict[str, Any]]:
    """The parts less any that is only someone's name, as a sentence of its own ("Brakka Ironmantle."): a label's
    remnant, never a line (scen184, 2026-12-12: a voice's "Brakka Ironmantle. Brakka Ironmantle, raises her warhammer"
    saved "Brakka Ironmantle Ironmantle." as her action)."""
    known = {name.strip().lower() for name in names if name.strip()}
    return [
        dict(part)
        for part in parts
        if part["quoted"] or re.sub(r"[\s.:,;!\u2026-]+$", "", str(part["text"])).strip().lower() not in known
    ]


def reformat_schema_labels(names: Sequence[str]) -> dict[str, Any]:
    """The schema for labels: one per numbered part, its kind, and a speaker and target from the people present."""
    who: dict[str, Any] = {"type": ["string", "null"], "enum": [*dict.fromkeys(names), None]}
    label = {
        "type": "object",
        "properties": {
            "n": {"type": "integer", "description": str(REFORMAT["descriptions"]["n"])},
            "kind": {"type": "string", "enum": list(REFORMAT["label_kinds"])},
            "speaker": {
                "type": ["string", "null"],
                "enum": [*dict.fromkeys(names), str(REFORMAT["unlisted"]), None],
                "description": STRUCTURED["descriptions"]["speaker"],
            },
            "target": {**who, "description": STRUCTURED["descriptions"]["target"]},
            "manner": {"type": ["string", "null"], "enum": [*CONTRACT["player_lines"]["manners"], None]},
        },
        "required": ["n", "kind", "speaker", "target", "manner"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"labels": {"type": "array", "items": label}},
        "required": ["labels"],
        "additionalProperties": False,
    }


def reformat_request(
    model: str, prose: str, names: Sequence[str], note: str = "", who: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """The reformat model's request: the instruction naming who may speak, each with who they are (``who``:
    name to a line about them, so a "her" isn't credited to a man: the operator's test-play, 2026-11-24, chat
    950d879c), the prose's numbered parts, the schema; on a retry, the requirements its last answer broke (``note``).

    The model labels the parts and never writes the prose again (Self Hosted AI, 2026-12-04: a reformat asked to re-type
    the narration as JSON looped at temperature 0 for 16,000 to 20,500 tokens, holding the 24gb tier's one slot five
    minutes at a time; and a rewrite was refused outright (faithful)). Its answer is a short list by construction."""
    described = [f"{name} ({(who or {})[name]})" if (who or {}).get(name) else name for name in dict.fromkeys(names)]
    listed = ", ".join(described) or "(no one: every part is narration)"
    instruction = (
        str(REFORMAT["label_instruction"])
        .replace("{{names}}", listed)
        .replace("{{unlisted}}", str(REFORMAT["unlisted"]))
    )
    # The parts as the labels number them: a name alone as a sentence is no part (without_name_scraps).
    parts = without_name_scraps(prose_parts(prose), names)
    numbered = "\n".join(f"{at}. {part['text']}" for at, part in enumerate(parts, start=1))
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": f"{instruction} {note}".strip()},
            {"role": "user", "content": numbered},
        ],
        "stream": False,
        "temperature": 0,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": str(REFORMAT["label_schema_name"]),
                "schema": reformat_schema_labels(names),
                "strict": True,
            },
        },
    }


def label_questions(
    parts: Sequence[Mapping[str, Any]],
    names: Sequence[str],
    you: str | None = None,
    seen: Mapping[str, str] | None = None,
) -> tuple[str, dict[str, dict[str, Any]]]:
    """The decision model's state and questions for labelling the parts (the operator, 2026-12-04: "finish the d1 port
    with RPG"; Self Hosted AI's A/B: d1-2b 92.3% on kind against Qwen 9B's 62.9% and Cydonia's 70.1%): per part, its
    kind (never for a quotation, which is speech by rule) and who says or does it, and whom it's aimed at. A speech tag
    ("she says") is told apart in code, not asked (speech_tag). ``you``: the seat's character, whom the narration
    calls "you". ``seen``: how the party sees each one it knows only by sight, by name ("Brannoc Two-Fists": "the
    half-orc dockhand"), their option's description, so a part that says "the half-orc" is his (scen198, 2026-12-13:
    one-shots decide198z/aa, his blows credited to him 4 of 30 with bare names, 21 of 30 with the description)."""
    decide = REFORMAT["decide"]
    # "a stranger" tells no one apart, and it drew a role-named person's lines to the first name listed (scen199: the
    # bartender's gossip, "Bartender": "a stranger", went to Brakka Ironmantle 14 of 14; with no description, to the
    # bartender 14 of 14, one-shots decide199d).
    nothing = str(CONTRACT["naming"]["nothing_known"]).lower()
    sighted = {name: text for name, text in dict(seen or {}).items() if str(text).strip().lower() != nothing}
    listed = list(dict.fromkeys(names))
    numbered = "\n".join(f"{at}. {part['text']}" for at, part in enumerate(parts, start=1))
    state = str(decide["state"]).replace("{{names}}", ", ".join(listed) or "no one").replace("{{parts}}", numbered)
    questions: dict[str, dict[str, Any]] = {}
    for at, part in enumerate(parts, start=1):
        if speech_tag(parts, at - 1):
            continue
        said = str(part["text"]).replace("'", "\u2019")
        if not part["quoted"]:
            questions[f"kind_{at}"] = {
                "type": "choice",
                "instructions": str(decide["kind"]).replace("{{n}}", str(at)).replace("{{text}}", said),
                "criteria": dict(decide["kinds"]),
            }
        # A quotation is someone's speech, never the narrator's: no "no one" for it (the operator's Missing Merchant,
        # chat f24fd2f9, 2026-12-11: the barkeep's "I can hear you, you know." saved as the narrator's, at 0.62).
        others = {
            key: value
            for key, value in dict(decide["speaker_others"]).items()
            if not (part["quoted"] and key == decide["no_one"])
        }
        questions[f"speaker_{at}"] = {
            "type": "choice",
            "instructions": str(decide["speaker"]).replace("{{n}}", str(at)).replace("{{text}}", said),
            "criteria": {**{name: sighted.get(name, "") for name in listed}, **others},
        }
        questions[f"target_{at}"] = {
            "type": "choice",
            "instructions": str(decide["target"]).replace("{{n}}", str(at)).replace("{{text}}", said),
            # The seat's option says it is the narration's "you" (contract reformat.decide.$you_target).
            "criteria": {
                **{name: str(decide["you_target"]) if name == you else sighted.get(name, "") for name in listed},
                **dict(decide["target_others"]),
            },
        }
    return state, questions


def speech_tag(parts: Sequence[Mapping[str, Any]], index: int) -> bool:
    """Whether a part only says who spoke ("she says.", "Mags mutters, low."): short, unquoted, beside a quotation, with
    a speech verb (contract reformat.decide.speech_verbs); or short and ending in a colon right before a quotation of
    its own paragraph ("The barrel-armed landlady: "She saves me…""), the speaker named and the speech to follow.
    Run101's maelis (chat 8ba28ee9, 2026-12-05): that colon line was kept as the GM's own line before Mags's speech."""
    part = parts[index]
    # Whom it's said to is no part of the tag's length (scen183, 2026-12-11: "The thin dice man (to Fennick Quill):" was
    # read as speech of its own, and the line after it saved as the narrator's).
    said = re.sub(r"\([^)]*\)", " ", str(part["text"]))
    if part["quoted"] or len(said.split()) > int(REFORMAT["decide"]["tag_max_words"]):
        return False
    after = parts[index + 1] if index + 1 < len(parts) else None
    if (
        str(part["text"]).rstrip().endswith(":")
        and after is not None
        and after["quoted"]
        and after["paragraph"] == part["paragraph"]
    ):
        return True
    beside = any(0 <= at < len(parts) and parts[at]["quoted"] for at in (index - 1, index + 1))
    verbs = "|".join(re.escape(verb) for verb in REFORMAT["decide"]["speech_verbs"])
    return beside and re.search(rf"\b(?:{verbs})\b", str(part["text"]), re.IGNORECASE) is not None


def labels_from_answers(
    answers: Mapping[str, Any] | None, parts: Sequence[Mapping[str, Any]], names: Sequence[str]
) -> list[dict[str, Any]]:
    """The decision model's answers as labels (_labelled_items' form): "no one" is no one, "someone not listed" the
    unlisted, a quotation speech, a tag a tag; a target only on a sure call (decide_certainty "reformat: target": an
    argmax target was right 27 to 30% of the time in Self Hosted AI's A/B)."""
    decide = REFORMAT["decide"]
    sure = float(CONTRACT["decide_certainty"]["reformat: target"])
    present = set(names)

    def choice(key: str) -> tuple[Any, float]:
        answer = (answers or {}).get(key) or {}
        probability = answer.get("probability")
        return answer.get("choice"), float(probability) if isinstance(probability, (int, float)) else 0.0

    labels: list[dict[str, Any]] = []
    for at, part in enumerate(parts, start=1):
        if speech_tag(parts, at - 1):
            labels.append({"n": at, "kind": "tag", "speaker": None, "target": None, "manner": None})
            continue
        kind = "say" if part["quoted"] else (choice(f"kind_{at}")[0] or "narrate")
        speaker, _ = choice(f"speaker_{at}")
        if speaker == decide["no_one"]:
            speaker = None
        elif speaker not in present and speaker is not None:
            speaker = str(REFORMAT["unlisted"])
        target, sureness = choice(f"target_{at}")
        if target not in present or sureness < sure:
            target = None
        labels.append({"n": at, "kind": kind, "speaker": speaker, "target": target, "manner": None})
    return labels


def _labelled_items(labels: Sequence[Any], prose: str, names: Sequence[str]) -> list[dict[str, Any]] | None:
    """The labels laid over the prose's own parts: each part's words as written (speech without its marks), narration
    of one paragraph joined, a speech tag ("she says") dropped; a part the model left unlabelled is narration."""
    parts = without_name_scraps(prose_parts(prose), names)
    if not parts:
        return None
    present = {name.casefold() for name in names}
    by_n: dict[int, Mapping[str, Any]] = {}
    for label in labels:
        if isinstance(label, Mapping) and isinstance(label.get("n"), int) and label["n"] not in by_n:
            by_n[int(label["n"])] = label
    if not by_n:
        return None
    out: list[dict[str, Any]] = []
    for at, part in enumerate(parts, start=1):
        label = by_n.get(at) or {}
        kind = label.get("kind") if label.get("kind") in REFORMAT["label_kinds"] else "narrate"
        if kind == "tag":
            continue
        speaker = label.get("speaker") if isinstance(label.get("speaker"), str) else None
        if speaker is not None and speaker.casefold() not in present:
            speaker = None
        target = label.get("target") if isinstance(label.get("target"), str) else None
        if target is not None and target.casefold() not in present:
            target = None
        if part["quoted"] and kind != "narrate" and speaker is not None:
            kind = "say"
        if speaker is None:
            kind = "narrate"
        text = str(part["text"])
        if kind == "say":
            text = text.strip('"\u201c\u201d').strip()
        previous = out[-1] if out else None
        if (
            kind == "narrate"
            and previous is not None
            and previous["fields"]["kind"] == "narrate"
            and previous.get("paragraph") == part["paragraph"]
        ):
            previous["text"] = f"{previous['text']} {text}"
            continue
        fields = {"kind": kind, "speaker": speaker, "target": target, "manner": label.get("manner")}
        out.append({"fields": fields, "text": text, "closed": True, "paragraph": part["paragraph"], "from_parts": True})
    # from_parts: the prose's own words by construction, so faithful() has nothing to hold them to (a dropped speech tag
    # would read as words lost).
    return [{key: value for key, value in item.items() if key != "paragraph"} for item in out] or None


def reformat_items(content: str, names: Sequence[str], prose: str = "") -> list[dict[str, Any]] | None:
    """The model's answer in structured_runs' form ({fields, text, closed}), anyone not present made narration; None
    when it isn't one. Labels over the prose's parts (reformat_request), or, from an older answer, items with their
    own text."""
    try:
        parsed = json.loads(content)
    except (TypeError, ValueError):
        return None
    labels = parsed.get("labels") if isinstance(parsed, Mapping) else None
    if isinstance(labels, list):
        return _labelled_items(labels, prose, names)
    items = parsed.get("items") if isinstance(parsed, Mapping) else None
    if not isinstance(items, list):
        return None
    present = {name.casefold() for name in names}
    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, Mapping) or not isinstance(item.get("text"), str):
            continue
        kind = item.get("kind") if item.get("kind") in STRUCTURED["kinds"] else "narrate"
        speaker = item.get("speaker") if isinstance(item.get("speaker"), str) else None
        if speaker is not None and speaker.casefold() not in present:
            speaker = None
        target = item.get("target") if isinstance(item.get("target"), str) else None
        if target is not None and target.casefold() not in present:
            target = None
        if speaker is None:
            kind = "narrate"
        fields = {"kind": kind, "speaker": speaker, "target": target, "manner": item.get("manner")}
        out.append({"fields": fields, "text": item["text"], "closed": True})
    return out or None


#: Words only a speaker says of themselves: an "action" with them in it is speech (build60's live run,
#: 2026-11-24: "Bram Holloway I assume a woman would require payment…" saved as an action line).
_FIRST_PERSON = re.compile(r"\b(?:I|I'm|I've|I'll|I'd|me|my|mine|myself|we|we're|we've|us|our|ours)\b", re.IGNORECASE)
#: The words that make an unquoted line someone's own speech, "mine" left out: "moves to the mine entrance" is an
#: action (the build82 gate; the build80 suite's Brother Aldric).
_SPOKEN_SELF = re.compile(r"\b(?:I|I'm|I've|I'll|I'd|me|my|myself|we|we're|we've|us|our|ours)\b", re.IGNORECASE)
_QUOTE = re.compile(r"[\"\u201c][^\"\u201d]*[\"\u201d]?")


def _forms(person: Mapping[str, Any]) -> list[str]:
    names = [str(person["name"]), *short_names(str(person["name"])), *(str(one) for one in person.get("aliases") or [])]
    return [name.strip() for name in names if name.strip()]


def _names_in(text: str, person: Mapping[str, Any]) -> bool:
    return any(re.search(rf"\b{re.escape(name)}\b", text) for name in _forms(person))


def _similar(a: str, b: str) -> bool:
    """Near-identical names ("Delphine Halloway" and "Bram Holloway"): the whole names or the last names alike."""

    def alike(x: str, y: str) -> bool:
        return SequenceMatcher(None, x.casefold(), y.casefold()).ratio() >= float(REFORMAT["similar_names"])

    return alike(a, b) or alike(a.split()[-1], b.split()[-1])


def _found_at(prose: str, text: str, start: int) -> int:
    """Where an item's words are in the prose, from ``start`` on (else anywhere); -1 when they aren't."""
    words = re.findall(r"[\w']+", text)[:8]
    if not words:
        return -1
    pattern = re.compile(r"\W+".join(re.escape(word) for word in words), re.IGNORECASE)
    found = pattern.search(prose, start) or pattern.search(prose)
    return found.start() if found is not None else -1


def _quoted_at(prose: str, at: int) -> bool:
    head = prose[:at]
    return head.count('"') % 2 == 1 or head.count("\u201c") > head.count("\u201d")


def _paragraph(prose: str, at: int) -> str:
    starts = [0, *(found.end() for found in re.finditer(r"\n\s*\n", prose))]
    begin = max(start for start in starts if start <= at)
    end = prose.find("\n\n", begin)
    return prose[begin : end if end >= 0 else len(prose)]


def _last_at(text: str, person: Mapping[str, Any]) -> int:
    """Where a text last names a person, or -1."""
    return max(
        (found.start() for name in _forms(person) for found in re.finditer(rf"\b{re.escape(name)}\b", text)),
        default=-1,
    )


def _pronouns(text: str) -> set[str]:
    """The subject pronouns a text's pronouns are (his: he), its quotes left out."""
    actions = CONTRACT["action_lines"]
    words = re.findall(r"[a-z]+", text.lower())
    return {actions["possessive_openers"].get(word, word) for word in words} & set(actions["subject_pronouns"])


#: A speech tag's addressee, "(to Fennick Quill)" or "(at the half-orc)".
_ADDRESSEE = re.compile(r"\((?:to|at)\s[^)]*\)", re.IGNORECASE)


def _speaker(person: Mapping[str, Any], prose: str, at: int, people: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    """Whose an item credited to ``person`` is, by the prose's own words (grounded). Names inside speech are
    whom it's said to, never who acts, so only the prose outside its quotes counts."""
    told = _QUOTE.sub(" ", _paragraph(prose, at) if at >= 0 else prose)
    # Whom a tag says it to is never who says it (scen199's landlady: "The landlady (to Fennick Quill): "That woman?
    # ..."" named only the seat outside the quotes, and her words were saved as Fennick's own).
    told = _ADDRESSEE.sub(" ", told)
    named = [one for one in people if _names_in(told, one)]
    # A pronoun of the paragraph's that no one it names accounts for may mean them ("Delphine Halloway waits. He
    # clears his throat."): theirs stays.
    accounted = {pronoun_of(one) for one in named} - {None}
    loose = _pronouns(told) - accounted
    theirs = pronoun_of(person)
    if _names_in(told, person) or (theirs in loose if theirs is not None else bool(loose)):
        return person
    owner = named[0] if len(named) == 1 else None
    opener = re.match(r"\W*(\w+)", told)
    word = opener.group(1).lower() if opener is not None else ""
    actions = CONTRACT["action_lines"]
    pronoun = actions["possessive_openers"].get(word) or (word if word in actions["subject_pronouns"] else None)
    if not named and pronoun is not None:
        before = _QUOTE.sub(" ", prose[: max(at, 0)])
        mentioned = sorted((one for one in people if _last_at(before, one) >= 0), key=lambda one: _last_at(before, one))
        meant = antecedent(pronoun, [str(one["id"]) for one in mentioned], people, strict=word == "their")
        owner = next((one for one in people if str(one["id"]) == meant), None)
    if owner is not None:
        return owner
    if _names_in(_QUOTE.sub(" ", prose), person):
        return person
    alike = [
        one
        for one in people
        if one is not person and _names_in(prose, one) and _similar(str(one["name"]), str(person["name"]))
    ]
    return alike[0] if len(alike) == 1 else person


def _addressed(
    text: str, people: Sequence[Mapping[str, Any]], speaker: Mapping[str, Any] | None
) -> Mapping[str, Any] | None:
    """Whom a line of speech calls by name ("Mr. Ashford, my husband is many things"): a name, or a title and a
    name, at its start or its end, set off by a comma."""
    for one in people:
        if one is speaker:
            continue
        for name in _forms(one):
            called = rf"(?:[A-Z][\w']*\.?\s+)?{re.escape(name)}"
            if re.match(rf"\W*{called}\s*[,!?]", text) or re.search(rf",\s*{called}\W*$", text):
                return one
    return None


def _aimed(
    fields: Mapping[str, Any],
    text: str,
    told: str,
    people: Sequence[Mapping[str, Any]],
    asker: Mapping[str, Any] | None,
) -> str | None:
    """Whom a line is aimed at, by the prose's own words (build60's live run, 2026-11-24, chat d219ba90: Delphine
    Halloway's answer to Quentin Ashford's question saved as said to Bram Holloway, and "(at Bram Holloway)
    pauses, reconsidering"). Speech: whom it calls by name; else the formatter's target when the line's
    paragraph names them outside its quotes; else whoever the reply answers. An action: the formatter's target
    only when the action names them, or a pronoun of it can mean them."""
    by_name = {str(one["name"]).casefold(): one for one in people}
    speaker = by_name.get(str(fields.get("speaker") or "").casefold())
    target = by_name.get(str(fields.get("target") or "").casefold())
    if fields.get("kind") == "say":
        called = _addressed(text, people, speaker)
        if called is not None:
            return str(called["name"])
        if target is None or target is speaker:
            return None
        if _names_in(told, target):
            return str(target["name"])
        return str(asker["name"]) if asker is not None and asker is not speaker else None
    if fields.get("kind") != "do" or target is None or target is speaker:
        return None
    words = set(re.findall(r"[a-z]+", text.lower()))
    fits = pronoun_of(target)
    # A pronoun the actor's own could be ("folds her hands") never aims it.
    own = pronoun_of(speaker) if speaker is not None else None
    words_of = CONTRACT["action_lines"]["pronoun_words"]
    # Nor a possessive, which marks what someone holds, never whom the action is at (scen188, 2026-12-12: "attacks the
    # watchman with his shortsword" saved "(at Brakka Ironmantle)", and the attack struck an ally).
    objects = set(words_of.get(fits, [])) - {fits, "his"} if fits and fits != own else set()
    return str(target["name"]) if _names_in(text, target) or words & objects else None


def _rejoined(items: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """A quote a speech tag cuts at its comma ("Romantic liaison," she repeats, "is...") one say line again, the
    tag's action after it (build60's live run, 2026-11-24, chat d219ba90: "Romantic liaison," saved alone)."""
    out: list[dict[str, Any]] = []
    for item in items:
        fields = item["fields"]
        speaker = fields.get("speaker")
        # The last say, with at most one line after it.
        says = [at for at in (len(out) - 1, len(out) - 2) if at >= 0 and out[at]["fields"].get("kind") == "say"]
        back = says[0] if says else None
        first = str(out[back]["text"]).rstrip().rstrip('"\u201d').rstrip() if back is not None else ""
        if (
            fields.get("kind") == "say"
            and speaker
            and back is not None
            and out[back]["fields"].get("speaker") == speaker
            and first.endswith(",")
            and all(one["fields"].get("speaker") in (speaker, None) for one in out[back + 1 :])
        ):
            second = str(item["text"]).strip()
            joined = f"{first} {second}" if second[:1].islower() else f"{first[:-1]}. {second}"
            out[back] = {**out[back], "text": joined}
            continue
        out.append(item)
    return out


def grounded(
    items: Sequence[Mapping[str, Any]],
    prose: str,
    people: Sequence[Mapping[str, Any]],
    asker: str | None = None,
) -> list[dict[str, Any]]:
    """The formatter's items held to the prose they came from (build60's live run, 2026-11-24, chat d219ba90:
    Delphine Halloway's speech credited to Bram Holloway, as action lines):

    - an item quoted in the prose, or with a speaker's own words in it (I, my, we...), is speech;
    - an item is the speaker's the prose's own words make it: when its paragraph, outside its quotes, names
      one present person (or, naming no one, opens on a pronoun meaning one: ActionLines.antecedent) and
      not the credited one, it's theirs; when the credited one is never named in the prose and someone with
      a near-identical name is, it's theirs;
    - whom it's aimed at is whom the prose says (_aimed: ``asker`` is whose line the reply answers);
    - a quote cut by its speech tag is one line (_rejoined)."""
    by_name = {str(one["name"]).casefold(): one for one in people}
    asked = by_name.get(str(asker or "").casefold())
    out: list[dict[str, Any]] = []
    cursor = 0
    for item in items:
        fields = dict(item["fields"])
        text = str(item["text"])
        at = _found_at(prose, text, cursor)
        cursor = at + 1 if at >= 0 else cursor
        person = by_name.get(str(fields.get("speaker") or "").casefold())
        if person is not None and fields.get("kind") != "say":
            if (at >= 0 and _quoted_at(prose, at)) or _FIRST_PERSON.search(_QUOTE.sub(" ", text) or text):
                fields = {**fields, "kind": "say", "manner": fields.get("manner") or "speak"}
        elif person is not None and at >= 0 and not _quoted_at(prose, at) and not _SPOKEN_SELF.search(text):
            # Speech that the prose never quoted is what they do (the build80 suite: Brother Aldric (to everyone):
            # "moves to the mine entrance").
            fields = {**fields, "kind": "do", "manner": None}
        if person is not None:
            person = _speaker(person, prose, at, people)
            fields = {**fields, "speaker": str(person["name"])}
            fields, text = _subject_fit(fields, text, prose, at, person)
            if fields.get("speaker") is None:
                out.append({**item, "fields": fields, "text": text})
                continue
            told = _QUOTE.sub(" ", _paragraph(prose, at) if at >= 0 else prose)
            fields = {**fields, "target": _aimed(fields, text, told, people, asked)}
        out.append({**item, "fields": fields, "text": text})
    return _rejoined(out)


_SENTENCE_END = re.compile(r"[.!?\u2026]\s+|[\"\u201d]\s+|\n")


def _lead(prose: str, at: int) -> str:
    """The words of an item's own sentence before it, its quotes left out ("The goblins" before "see him coming")."""
    if at <= 0:
        return ""
    head = prose[:at]
    ends = [found.end() for found in _SENTENCE_END.finditer(head)]
    return _QUOTE.sub(" ", head[ends[-1] if ends else 0 :]).strip(" \t,;:\u2014-")


#: Words that open a sentence without being its subject ("Then", "Below,", "Slowly").
_OPENERS = frozenset(
    "then and but so now still yet below above behind beside meanwhile instead suddenly finally once again also "
    "here there outside inside nearby beyond across".split()
)


def _subject_words(lead: str) -> list[str]:
    """A lead's words past its openers (adverbs, conjunctions, a clause set off by a comma): its subject, if any."""
    part = lead.rsplit(",", 1)[-1] if "," in lead else lead
    words = re.findall(r"[A-Za-z']+", part.lower())
    while words and (words[0] in _OPENERS or words[0].endswith("ly")):
        words.pop(0)
    return words


def _subject_fit(
    fields: dict[str, Any], text: str, prose: str, at: int, person: Mapping[str, Any]
) -> tuple[dict[str, Any], str]:
    """An action held to its own sentence's subject (the build80 suite, 2026-11-26: "Torvald Greyhelm see him coming
    and scatter" from "The goblins see him coming and scatter"; "Briar seem to beckon" from "The lights seem to
    beckon"; "Elda Ashby Instead, she whispers..."):

    - its sentence opens on words naming someone or something else: narration, the sentence whole;
    - it opens on the actor's own subject pronoun ("She charges..."): theirs, the pronoun dropped;
    - on their possessive ("Her fingers brush..."): theirs, as "'s fingers brush...";
    - it is a sentence of its own (a capital that isn't their name: "Instead, she whispers"): narration."""
    if fields.get("kind") != "do":
        return fields, text
    narrated = {**fields, "kind": "narrate", "speaker": None, "target": None}
    lead = _lead(prose, at)
    theirs = pronoun_of(person)
    forms = CONTRACT["action_lines"]["pronoun_words"]
    # Whose pronoun unknown, any pronoun may be theirs.
    words = forms.get(theirs, []) if theirs else [word for one in forms.values() for word in one]
    if lead and not _names_in(lead, person) and _subject_words(lead) and not set(_subject_words(lead)) & set(words):
        return narrated, f"{lead} {text}".strip()
    opener = re.match(r"\s*([A-Za-z']+)\b\s*(.*)", text, re.DOTALL)
    if opener is None:
        return fields, text
    first, rest = opener.group(1), opener.group(2)
    possessive = CONTRACT["action_lines"]["possessive_openers"].get(first.lower())
    if first.lower() == theirs and rest:
        return fields, rest
    if possessive is not None and possessive == theirs and rest:
        return fields, f"'s {rest}"
    if first[:1].isupper() and not _names_in(text[: len(first) + 40], person) and first != "I":
        return narrated, text
    return fields, text


def _words(text: str) -> list[str]:
    return re.findall(r"[\w']+", text.casefold())


def faithful(prose: str, items: Sequence[Mapping[str, Any]]) -> bool:
    """Whether the items are the prose re-sorted, not rewritten: nearly every word of it kept
    (min_kept), almost none added (max_added), and in the prose's own order (min_in_order): a sentence cut
    into pieces with other lines between them is a rewrite."""
    had = _words(prose)
    got = _words(" ".join(str(item["text"]) for item in items))
    if not had:
        return False
    in_order = sum(
        block.size for block in difflib.SequenceMatcher(None, had, got, autojunk=False).get_matching_blocks()
    )
    if in_order / len(had) < float(REFORMAT["min_in_order"]):
        return False
    pool = {word: had.count(word) for word in set(had)}
    kept = 0
    for word in got:
        if pool.get(word, 0) > 0:
            pool[word] -= 1
            kept += 1
    return kept / len(had) >= float(REFORMAT["min_kept"]) and (len(got) - kept) / len(had) <= float(
        REFORMAT["max_added"]
    )


def rendered_runs(runs: Sequence[Mapping[str, Any]]) -> str:
    """The reformatted runs as the decision model reads them: one line each, who, what kind, how and to whom."""
    shown: list[str] = []
    for run in runs:
        who = str(run.get("speaker_name") or ("the narrator" if run.get("speaker_id") is None else "someone"))
        for line in run.get("lines") or []:
            kind = str(line.get("kind") or "narrate")
            how = ", ".join(
                one
                for one in [
                    str(line.get("manner") or "") if kind == "say" else "",
                    f"to {line.get('target_name') or line.get('target_id')}"
                    if line.get("target_name") or line.get("target_id")
                    else "",
                ]
                if one
            )
            text = f'"{line.get("text")}"' if kind == "say" else str(line.get("text") or "")
            shown.append(f"[{kind}] {who}{f' ({how})' if how else ''}: {text}")
    return "\n".join(shown)


def narration_about(runs: Sequence[Mapping[str, Any]], people: Sequence[Mapping[str, Any]]) -> list[str]:
    """The narration sentences that name a present person or open with a subject pronoun: the ones an action
    might hide in, each checked on its own (the operator, 2026-11-24)."""
    pronouns = ("he ", "she ", "they ")
    found: list[str] = []
    for run in runs:
        if run.get("speaker_id") is not None:
            continue
        for line in run.get("lines") or []:
            for sentence in re.split(r"(?<=[.!?])\s+", str(line.get("text") or "")):
                said = sentence.strip()
                lowered = said.lower()
                named = any(str(one["name"]).split()[0].lower() in lowered for one in people if str(one["name"]))
                if said and (named or lowered.startswith(pronouns)):
                    found.append(said)
    return found


def check_questions(
    runs: Sequence[Mapping[str, Any]] = (), people: Sequence[Mapping[str, Any]] = ()
) -> dict[str, dict[str, Any]]:
    """The format requirements, one question each (contract reformat checks), met or not; and each
    narration sentence about a present person, asked on its own whether it's an action (citing it)."""
    questions = {
        f"format_{key}": {
            "type": "choice",
            "instructions": str(REFORMAT["check_instructions"]).replace("{{requirement}}", str(requirement)),
            "criteria": dict(REFORMAT["check_options"]),
        }
        for key, requirement in REFORMAT["checks"].items()
    }
    for index, sentence in enumerate(narration_about(runs, people)):
        questions[f"action_{index}"] = {
            "type": "choice",
            "instructions": str(REFORMAT["action_check"]).replace("{{sentence}}", sentence),
            "criteria": dict(REFORMAT["action_options"]),
        }
    return questions


def failed_checks(
    answers: Mapping[str, Any] | None,
    runs: Sequence[Mapping[str, Any]] = (),
    people: Sequence[Mapping[str, Any]] = (),
) -> list[str]:
    """The requirements the decision model says the lines break, in the contract's words; and each sentence
    it says is an action, cited."""
    failed = [
        str(requirement)
        for key, requirement in REFORMAT["checks"].items()
        if ((answers or {}).get(f"format_{key}") or {}).get("choice") == "fails"
    ]
    actions = [
        sentence
        for index, sentence in enumerate(narration_about(runs, people))
        if ((answers or {}).get(f"action_{index}") or {}).get("choice") == "an action"
    ]
    if actions:
        failed.append(str(REFORMAT["action_note"]).replace("{{sentences}}", " | ".join(actions)))
    return failed
