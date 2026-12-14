# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a model is given for a character's next reply: the server's twin of the client's
assemblePrompt (client/src/features/prompt/assemble.ts), held to the same cases
(contract/prompt-cases.json, run by Prompt_test.py and by the client's suite).

1. System: the speaker's system prompt (or the contract's default), then the card's description,
   personality, scenario, the persona and the example dialogue.
2. History: the branch's story messages only (``story_channels``); out-of-character table talk
   never enters the story. The speaker's lines are the assistant's; everyone else's the user's,
   named when the chat has several voices.
3. The author's note at ``author_note_depth`` messages from the end, then the speaker's
   post-history instructions last.
Modes: ``reply`` (the next character turn), ``continue`` (the last message is the character's own and
the model carries on, so the post-history instructions go before it) and ``impersonate`` (the
person's own next line, asked for by the contract's instruction at the end).

4. Lore (World Info, Lore.py): its sections sit around the card (``before_char``, ``after_char``),
   the examples and the author's note; its depth entries go into the history at their depth.
5. Budget: the context window less the reply's room. Oldest history goes first; the system text,
   the note, the lore and the instructions always stay.
"""

import math
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

# Resolves only at runtime, through the extensions namespace path.
from zephyrex.extensions.ai_character.Contract import CONTRACT, PROMPT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Instruct import render_story_string  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Macros import MacroContext, expand_all, expand_macros  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Naming import hidden_names, shown_text  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Party import one_line  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.PlayerLines import (  # type: ignore[import-not-found]
    banners_as_prose,
    company_lines,
    meta_lines,
)
from zephyrex.extensions.ai_chat.Pronouns import pronoun_rule, with_pronouns  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Regex import apply_regex  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.RollOutcome import roll_outcome, roll_quoted  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.SpeechOptions import manner_forms, prompt_manners  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.VoiceGuard import (  # type: ignore[import-not-found]
    _hold_form,
    instruction_echo,
    without_table_lines,
)

PERSONA: dict[str, Any] = CONTRACT["persona"]
GROUP_SETTINGS: dict[str, Any] = CONTRACT["group_settings"]
DEFAULT_USER_NAME = "User"
NARRATOR = "Narrator"


def estimate_tokens(message: Mapping[str, str]) -> int:
    return int(math.ceil(len(message["content"]) / PROMPT["characters_per_token"]) + PROMPT["message_overhead_tokens"])


@dataclass(frozen=True)
class Assembled:
    messages: list[dict[str, str]]
    dropped: int
    # The chat's and the global variables after the prompt's macros set them (assemble_prompt only).
    variables: dict[str, dict[str, str]] | None = None
    # "Start reply with" (audit gap 3): the last message's text, which the stored reply begins with.
    prefill: str | None = None


def prompt_layout(given: Sequence[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    """The prompt manager's layout (A16): the given sections in their order (unknown and repeated
    ones dropped), then any section it leaves out, on, in the contract's order."""
    known = PROMPT["sections"]
    layout: list[dict[str, Any]] = []
    for section in given or []:
        if section.get("id") in known and all(kept["id"] != section["id"] for kept in layout):
            layout.append(
                {
                    "id": section["id"],
                    "enabled": bool(section.get("enabled", True)),
                    "max_tokens": section.get("max_tokens"),
                }
            )
    return layout + [
        {"id": id_, "enabled": True, "max_tokens": None} for id_ in known if all(kept["id"] != id_ for kept in layout)
    ]


OWN_PROMPT_PREFIX = "custom:"


def own_prompt_of(entry: Mapping[str, Any]) -> dict[str, Any] | None:
    """A layout entry as a person's own prompt (audit gap 3), or None when it isn't one or can't be
    used: in the system message at its place in the order, or a message of its role at a depth."""
    prompt_id, content = entry.get("id"), entry.get("content")
    if not isinstance(prompt_id, str) or not prompt_id.startswith(OWN_PROMPT_PREFIX) or not isinstance(content, str):
        return None
    depth, budget = entry.get("depth"), entry.get("max_tokens")
    name = entry.get("name")
    return {
        "id": prompt_id,
        "name": name if isinstance(name, str) else prompt_id[len(OWN_PROMPT_PREFIX) :],
        "content": content,
        "role": entry.get("role") if entry.get("role") in ("user", "assistant") else "system",
        "position": "depth" if entry.get("position") == "depth" else "system",
        "depth": depth if isinstance(depth, int) and not isinstance(depth, bool) and depth >= 0 else 0,
        "enabled": entry.get("enabled") is not False,
        "max_tokens": budget if isinstance(budget, int | float) and not isinstance(budget, bool) else None,
    }


def prefill_of(given: Sequence[Mapping[str, Any]] | None) -> str:
    """The layout's "start reply with" text (audit gap 3), when it has one turned on."""
    entry = next((one for one in given or [] if one.get("id") == "prefill"), None)
    content = entry.get("content") if entry is not None else None
    return content if entry is not None and entry.get("enabled") is not False and isinstance(content, str) else ""


def prompt_order(given: Sequence[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    """The system message's order: the given sections and the person's own system prompts in the
    layout's order (repeats dropped, at most the contract's number of own prompts), then the sections
    it leaves out, on."""
    known = PROMPT["sections"]
    order: list[dict[str, Any]] = []
    own = 0
    for entry in given or []:
        entry_id = entry.get("id")
        if not isinstance(entry_id, str) or any(kept["id"] == entry_id for kept in order):
            continue
        if entry_id in known:
            budget = entry.get("max_tokens")
            order.append(
                {
                    "id": entry_id,
                    "enabled": entry.get("enabled") is not False,
                    "max_tokens": budget if isinstance(budget, int | float) and not isinstance(budget, bool) else None,
                }
            )
            continue
        prompt = own_prompt_of(entry)
        if prompt is not None and own < PROMPT["own_prompts"]:
            own += 1
            order.append(prompt)
    return order + [
        {"id": id_, "enabled": True, "max_tokens": None} for id_ in known if all(kept["id"] != id_ for kept in order)
    ]


def _capped(text: str, max_tokens: int | None) -> str:
    """A section cut to its token budget (characters at the contract's ratio), whitespace trimmed."""
    text = text.strip()
    if max_tokens is None:
        return text
    return text[: max_tokens * PROMPT["characters_per_token"]].rstrip()


# The sections a context template's story string stands in for (audit gap 4).
_STORY_SECTIONS = frozenset(
    ("main", "description", "personality", "scenario", "persona", "lore_before_char", "lore_after_char", "examples")
)


def _story_system(
    template: Mapping[str, Any] | None,
    texts: Mapping[str, str],
    order: Sequence[Mapping[str, Any]],
    fill: Callable[[str], str],
    speaker: Mapping[str, Any],
    persona: Mapping[str, Any] | None,
    lore: Mapping[str, str],
) -> str | None:
    """The system message from a context template's story string (audit gap 4), or None without
    one: the story (its chat start closing it), then this app's own sections it has no place for."""
    story_string = str((template or {}).get("story_string") or "")
    if not story_string.strip():
        return None
    separator = str((template or {}).get("example_separator") or "")
    examples = str(speaker.get("example_messages") or "").strip()
    story = render_story_string(
        story_string,
        {
            "system": texts.get("main", ""),
            "description": texts.get("description", ""),
            "personality": str(speaker.get("personality") or ""),
            "scenario": str(speaker.get("scenario") or ""),
            "persona": str(persona["description"]) if persona is not None else "",
            "wiBefore": lore.get("before_char", ""),
            "wiAfter": lore.get("after_char", ""),
            "loreBefore": lore.get("before_char", ""),
            "loreAfter": lore.get("after_char", ""),
            "mesExamples": (f"{separator}\n" if separator else "") + examples if examples else "",
        },
    )
    chat_start = str((template or {}).get("chat_start") or "")
    opening = fill("\n".join(part for part in (story, chat_start) if part.strip())).strip()
    rest = _system_text(texts, [entry for entry in order if entry["id"] not in _STORY_SECTIONS], fill)
    return "\n\n".join(part for part in (opening, rest) if part)


def _system_text(texts: Mapping[str, str], layout: Sequence[Mapping[str, Any]], fill: Callable[[str], str]) -> str:
    # Each section is cut to its budget once its macros are filled in: the budget is what the model reads.
    # A person's own prompt in the system message sits at its place in the order (audit gap 3).
    parts = [
        _capped(fill(section["content"] if "content" in section else texts[section["id"]]), section["max_tokens"])
        for section in layout
        if section["enabled"]
        and (section.get("position") == "system" if "content" in section else section["id"] in texts)
    ]
    return "\n\n".join(part for part in parts if part)


REASONING_PAIRS: list[list[str]] = CONTRACT["reasoning"]["pairs"]


def split_reasoning(text: str) -> tuple[str, str]:
    """A reply's reasoning blocks (A45; the contract's tag pairs) and the reply without them.
    A block still open at the end (the model was cut off thinking) is reasoning to the end."""
    reasoning: list[str] = []
    reply = text
    for opening, closing in REASONING_PAIRS:
        pattern = re.compile(re.escape(opening) + r"([\s\S]*?)(?:" + re.escape(closing) + r"|$)\s*")
        reasoning += [found.strip() for found in pattern.findall(reply) if found.strip()]
        reply = pattern.sub("", reply)
    return "\n\n".join(reasoning), reply.strip()


def story_text(text: str) -> str:
    """A line as story: its thinking (kept on the line, shown folded) taken out, else the line as it is."""
    if not any(opening in text for opening, _closing in REASONING_PAIRS):
        return text
    return split_reasoning(text)[1]


SAFETY = CONTRACT["safety"]


def safety_text(safety: Mapping[str, Any] | None) -> str:
    """The table's safety tools as the model reads them (A25): the content rating, the lines (never
    in the story) and the veils (only off-screen). Nothing when none is set."""
    if not safety:
        return ""
    rating = safety.get("content_rating")
    lines = [line for line in safety.get("lines", []) if line.strip()]
    veils = [veil for veil in safety.get("veils", []) if veil.strip()]
    parts = [
        SAFETY["rating_text"][rating] if rating in SAFETY["rating_text"] else "",
        SAFETY["lines_prefix"] + "; ".join(lines) + "." if lines else "",
        SAFETY["veils_prefix"] + "; ".join(veils) + "." if veils else "",
    ]
    kept = [part for part in parts if part]
    return "\n".join([SAFETY["heading"], *kept]) if kept else ""


TABLE = CONTRACT["table"]


def table_notes_text(notes: Sequence[Mapping[str, Any]] | None) -> str:
    """The table's notes as the model reads them (A11): one labelled line each, under a heading."""
    kept = [
        f"{TABLE['note_labels'][note['kind']]}: {note['text'].strip()}"
        for note in notes or []
        if note["kind"] in TABLE["note_labels"] and note["text"].strip()
    ]
    return "\n".join([TABLE["notes_heading"], *kept]) if kept else ""


CAMPAIGN = CONTRACT["campaign"]


def _dial(dial: Mapping[str, str], value: int) -> str:
    if value == 0:
        return ""
    side = dial["left"] if value < 0 else dial["right"]
    return f"{'very' if abs(value) >= 2 else 'somewhat'} {side}"


def gm_style_text(frame: Mapping[str, Any] | None) -> str:
    """The campaign's GM style (A20), for the GM's own voices only (narration and the table GM);
    nothing when there is none. Character replies never read it (frame_text leaves it out)."""
    style = str((frame or {}).get("gm_style") or "").strip()
    return CAMPAIGN["gm_style_prefix"] + style if style else ""


def open_hooks_text(frame: Mapping[str, Any] | None) -> str:
    """The campaign's open hooks (WikiReads.open_hooks), for the GM's own voices only, like its GM style; nothing when
    none is open (contract campaign.$open_hooks)."""
    hooks = [hook for hook in (frame or {}).get("hooks") or [] if str(hook.get("name") or "").strip()]
    if not hooks:
        return ""
    told = [
        f"- {str(hook['name']).strip()}"
        + (f": {str(hook.get('description') or '').strip()}" if hook.get("description") else "")
        for hook in hooks
    ]
    return "\n".join([CAMPAIGN["open_hooks_prefix"], *told])


def frame_text(frame: Mapping[str, Any] | None) -> str:
    """A campaign's frame as the model reads it (A57): the table's agreement, part by part; parts
    left empty are left out, and nothing when there is no frame."""
    if not frame:
        return ""
    dials = frame.get("dials") or {}
    tone = [_dial(dial, int(dials.get(dial["id"], 0))) for dial in CAMPAIGN["dials"]]
    pillars = frame.get("pillars") or {}
    weights = [
        f"{pillar} ({CAMPAIGN['pillar_words'][int(pillars[pillar])]})"
        for pillar in CAMPAIGN["pillars"]
        if int(pillars.get(pillar, 0)) > 0
    ]
    themes = [theme.strip() for theme in frame.get("themes") or [] if theme.strip()]
    truths = [truth.strip() for truth in frame.get("truths") or [] if truth.strip()]
    structure = frame.get("structure")
    lines = [
        f"Premise: {frame['premise'].strip()}" if (frame.get("premise") or "").strip() else "",
        f"Genre: {frame['genre'].strip()}" if (frame.get("genre") or "").strip() else "",
        "Tone: " + "; ".join(part for part in tone if part) + "." if any(tone) else "",
        "Themes: " + "; ".join(themes) + "." if themes else "",
        "Weight of play: " + ", ".join(weights) + "." if weights else "",
        f"Structure: {CAMPAIGN['structure_words'][structure]}." if structure in CAMPAIGN["structure_words"] else "",
        "Setting truths:\n" + "\n".join(f"- {truth}" for truth in truths) if truths else "",
        # The mode said with what it means (contract campaign.resolution_rules): "Resolution: narrative." alone had the
        # narrator write an attack roll for a stab in a narrative campaign (the operator, 2026-12-13).
        f"Resolution: {frame['resolution_mode']}. {CAMPAIGN['resolution_rules'][frame['resolution_mode']]}"
        if frame.get("resolution_mode") in CAMPAIGN["resolution_modes"]
        else "",
    ]
    kept = [line for line in lines if line]
    # Mechanics are never invented by a model (the operator, 2026-11-21): rolls go to the table or the VTT.
    return "\n".join([CAMPAIGN["heading"], *kept, CAMPAIGN["mechanics_rule"]]) if kept else ""


SCENARIO = CONTRACT["scenario"]


def scenario_text(scenario: Mapping[str, Any] | None) -> str:
    """A running scenario as the GM sees it (A59, A60): what is going on, who wants what, the clocks
    (those about to fill flagged), each secret with its clues found or not, the beats still to come
    and how it can end. Parts left empty are left out; nothing when there is no scenario."""
    if not scenario:
        return ""

    def said(key: str) -> str:
        return (scenario.get(key) or "").strip()

    cast = [
        f"- {person['name'].strip()}"
        + (f" ({person['disposition'].strip()})" if (person.get("disposition") or "").strip() else "")
        + (f": wants {person['agenda'].strip()}" if (person.get("agenda") or "").strip() else "")
        + (f". Secret: {person['secret'].strip()}" if (person.get("secret") or "").strip() else "")
        for person in scenario.get("cast") or []
        if (person.get("name") or "").strip()
    ]
    places = [place.strip() for place in scenario.get("places") or [] if place.strip()]
    clocks = []
    for clock in scenario.get("clocks") or []:
        filled, segments = int(clock["filled"]), int(clock["segments"])
        state = (
            "full"
            if filled >= segments
            else "close to filling"
            if segments - filled <= SCENARIO["close_segments"]
            else ""
        )
        clocks.append(
            f"- {clock['name'].strip()}: {min(filled, segments)}/{segments}"
            + (f" ({state})" if state else "")
            + (f"; advances when {clock['advances'].strip()}" if (clock.get("advances") or "").strip() else "")
            + (f"; when full: {clock['when_full'].strip()}" if (clock.get("when_full") or "").strip() else "")
        )
    secrets = []
    for secret in scenario.get("secrets") or []:
        clues = [
            f"{clue['text'].strip()} ({'found' if clue['found'] else 'not found'})"
            for clue in secret.get("clues") or []
            if clue["text"].strip()
        ]
        found = any(clue["found"] for clue in secret.get("clues") or [])
        secrets.append(
            f"- {secret['truth'].strip()} [{'learned' if found else 'not yet learned'}]"
            + (f". Clues: {'; '.join(clues)}" if clues else "")
        )
    beats = [beat["text"].strip() for beat in scenario.get("beats") or [] if not beat["done"] and beat["text"].strip()]
    outcomes = [outcome.strip() for outcome in scenario.get("outcomes") or [] if outcome.strip()]
    lines = [
        f"Premise: {said('premise')}" if said("premise") else "",
        f"Hook: {said('hook')}" if said("hook") else "",
        f"Stakes: {said('stakes')}" if said("stakes") else "",
        f"Situation: {said('situation')}" if said("situation") else "",
        "Cast:\n" + "\n".join(cast) if cast else "",
        "Places: " + "; ".join(places) + "." if places else "",
        "Clocks:\n" + "\n".join(clocks) if clocks else "",
        "Secrets and clues:\n" + "\n".join(secrets) if secrets else "",
        "Beats still to come: " + "; ".join(beats) + "." if beats else "",
        "It can end: " + "; ".join(outcomes) + "." if outcomes else "",
    ]
    kept = [line for line in lines if line]
    return "\n".join([SCENARIO["heading"], *kept]) if kept else ""


def named_by_id(characters: Sequence[Mapping[str, Any]], persona: Mapping[str, Any] | None) -> dict[str, str]:
    """Each speaker's name by id: the chat's characters, and the seat's person (the persona, with its id), whose own
    lines are theirs, never the narrator's (the operator's Missing Merchant, 2026-12-12: the seat's lines read as
    "Narrator: Quentin Ashford (to everyone): ...", answered with one line each, and the story stalled)."""
    names = {str(character["id"]): str(character["name"]) for character in characters}
    if persona is not None and persona.get("id") and persona.get("name"):
        names.setdefault(str(persona["id"]), str(persona["name"]))
    return names


def _own_line(turn: Mapping[str, Any], persona: Mapping[str, Any] | None) -> bool:
    """Whether a turn is the person's own: a user line, or, in a campaign, their seat's character line (the client saves
    a seated person's lines as the seat's, as BLL_AI_Chat.by_person reads them). The operator's Missing Merchant stab,
    2026-12-13, chat f24fd2f9: Quentin Ashford's "Stabs the partner in the back" was saved as his seat's line, so the
    act clause (contract prompt.$act_told) never reached the narrator, and Mira grabbed his wrist."""
    if turn["role"] == "user":
        return True
    seat = str(persona.get("id") or "") if persona is not None else ""
    return bool(seat) and turn["role"] == "character" and str(turn.get("speaker_character_id") or "") == seat


def _read(turn: Mapping[str, Any]) -> bool:
    """Whether the model reads a turn: neither X-carded (A25) nor hidden by the person (/hide, gap 10), nor the VTT's
    bare hold ("Ysolde's Rivermen holds."), which tells the story nothing and taught the story model to write holds of
    its own (scen186's hooded-stranger, 2026-12-12: Brakka's blow on Tobin answered "The watchman holds.")."""
    if turn.get("channel") == "roll" and _hold_form(str(turn.get("content") or "")):
        return False
    return not turn.get("x_carded", False) and not turn.get("hidden", False)


def character_note(character: Mapping[str, Any]) -> dict[str, Any] | None:
    """The Character's Note (SillyTavern's depth prompt, V2 ``extensions.depth_prompt``).

    The speaker's own line at a depth in the history, with its role. Depth 4 and the system role
    when unset, as SillyTavern's defaults; None when the card has none. The twin of assemble.ts's
    ``characterNote``.
    """
    note = (character.get("extensions") or {}).get("depth_prompt")
    if not isinstance(note, Mapping):
        return None
    prompt = note.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return None
    depth = note.get("depth")
    role = note.get("role")
    return {
        "content": prompt,
        "depth": depth
        if isinstance(depth, int) and not isinstance(depth, bool) and depth >= 0
        else PROMPT["author_note_depth"],
        "role": role if role in ("user", "assistant") else "system",
    }


_ROLLED = re.compile(r"\brolled \d+\b", re.IGNORECASE)


def _round_roll(
    history: Sequence[Mapping[str, Any]], story: Collection[str], persona: Mapping[str, Any] | None = None
) -> str | None:
    """The latest roll result since the person's latest line (a roll line that says what it rolled, not the stakes
    said before it), or None. The person's line is their own by _own_line: in a campaign their seat's character line
    (the operator's Missing Merchant, chat f24fd2f9: Mira's Stealth roll on the way in was still "the latest roll this
    round" 17 lines later, after the stab). Twin of assemble.ts's roundRoll."""
    for turn in reversed(history):
        if turn["channel"] not in story or not _read(turn):
            continue
        if _own_line(turn, persona):
            return None
        content = str(turn["content"]).strip()
        if turn["channel"] == "roll" and _ROLLED.search(content):
            return content
    return None


def _story_only(turn: Mapping[str, Any]) -> dict[str, Any] | None:
    """A narrator's or character's story line as the story model reads it: without the table's own words
    (without_table_lines), a model's out-of-character note, a copied company line or a line that only repeats an
    instruction, each kept on the saved line and flagged there (OutputFlags); None when nothing else was in it. Every
    other turn as it is. Twin of assemble.ts's storyTurns."""
    if turn["role"] not in ("narrator", "character") or turn["channel"] == "roll":
        return dict(turn)
    noise = {*meta_lines(str(turn["content"])), *company_lines(str(turn["content"]))}
    content = "\n".join(
        line
        for line in banners_as_prose(without_table_lines(str(turn["content"]))).split("\n")
        if line.strip() not in noise and not (line.strip() and instruction_echo(line))
    ).strip()
    return {**turn, "content": content} if content else None


def _history_message(
    turn: Mapping[str, Any],
    speaker_id: str,
    names_by_id: Mapping[str, str],
    group: bool,
    user_name: str,
    narrating: bool = False,
    include_names: bool = False,
) -> dict[str, str]:
    if any(opening in turn["content"] for opening, _closing in REASONING_PAIRS):
        # A model's reasoning is never read back to it (A45), from any role: the narrator's lines keep
        # their thinking too (folded under them in the chat).
        turn = {**turn, "content": split_reasoning(turn["content"])[1]}
    if turn["role"] == "character" and turn["speaker_character_id"] == speaker_id:
        # A template that names every turn (audit gap 4) names the speaker's own too.
        own = names_by_id.get(speaker_id)
        content = f"{own}: {turn['content']}" if include_names and own else turn["content"]
        return {"role": "assistant", "content": content}
    if turn["channel"] == "roll":
        # Marked as the table's, never a line to copy (contract prompt.$roll_mark).
        return {"role": "system", "content": str(PROMPT["roll_mark"]).replace("{{line}}", str(turn["content"]))}
    if turn["role"] == "system":
        return {"role": "system", "content": turn["content"]}
    if narrating and turn["role"] == "narrator":
        # The narrator's own past narration is its own voice.
        return {"role": "assistant", "content": turn["content"]}
    if turn["role"] == "narrator":
        name = NARRATOR
    elif turn["role"] == "user":
        name = user_name
    else:
        name = names_by_id.get(turn["speaker_character_id"] or "", NARRATOR)
    named = group or include_names or turn["role"] != "user"
    # A structured line names its speaker already ("Mags Thornbury (to everyone): ..."): a second label taught the
    # narrator to write "Mags Thornbury: Mags Thornbury (to everyone): ..." into its prose (build96's Tavern Start).
    told = str(turn["content"]).lstrip()
    if named and any(told.startswith(f"{name}{mark}") for mark in (" ", "'", "\u2019", ":")):
        named = False
    return {"role": "user", "content": f"{name}: {turn['content']}" if named else turn["content"]}


def _line_of(character: Mapping[str, Any], user: str) -> str:
    """A character's one-line, its own name and the person's filled in (no macro side effects)."""
    description = str(character.get("description") or "")
    filled = description.replace("{{char}}", str(character["name"]).strip()).replace("{{user}}", user)
    line: str = with_pronouns(character, one_line(filled))
    return line


def cast_rule(
    template: str, persona: Mapping[str, Any] | None, characters: Sequence[Mapping[str, Any]], speaker_id: str
) -> str:
    """Whom a voice never writes for, by name and how they look: the person's seat first (marked as the
    player), then every cast member but the speaker; nothing when there's no one."""
    names: list[str] = []
    seat = str(persona["name"]).strip() if persona is not None else ""
    if persona is not None and seat:
        marks = [PROMPT["player_label"], one_line(str(persona.get("description") or ""))]
        names.append(f"{seat} ({'; '.join(mark for mark in marks if mark)})")
    for character in characters:
        name = str(character["name"]).strip()
        if not name or character.get("id") == speaker_id:
            continue
        line = _line_of(character, seat or "{{user}}")
        names.append(f"{name} ({line})" if line else name)
    return template.replace("{{names}}", ", ".join(names)) if names else ""


def narrate_rule(
    persona: Mapping[str, Any] | None,
    characters: Sequence[Mapping[str, Any]],
    solo: bool = False,
    system: str | None = None,
) -> str:
    """The narrator's rule: never the person's seat (named first, as the player); any other cast member
    only in an @@Name interlude, each named with how they look. ``solo`` (the chat's multi_actor off: the
    operator, 2026-11-24, "each character turn (/narrator) is one model call"): it voices no one."""
    voiced = [character for character in characters if str(character["name"]).strip()]
    seat_name = (str(persona["name"]).strip() if persona is not None else "") or "{{user}}"
    # The play-test: the narrator told the person their own habits ("you never quite...").
    seat_rule = str(PROMPT["narrate_seat"]).replace("{{seat_name}}", seat_name)
    if solo:
        return f"{PROMPT['narrate_open']} {seat_rule} {PROMPT['narrate_solo']}"
    if not voiced:
        return f"{PROMPT['narrate_open']} {seat_rule}"
    marks = [PROMPT["player_label"], one_line(str((persona or {}).get("description") or ""))]
    names = []
    for character in voiced:
        line = _line_of(character, seat_name)
        name = str(character["name"]).strip()
        names.append(f"{name} ({line})" if line else name)
    example = str(voiced[0]["name"]).strip()
    rule = (
        str(PROMPT["narrate_cast"])
        .replace("{{seat}}", f"{seat_name} ({'; '.join(mark for mark in marks if mark)})")
        .replace("{{seat_name}}", seat_name)
        .replace("{{example}}", example)
        .replace("{{names}}", ", ".join(names))
        .replace("{{manner_forms}}", manner_forms(prompt_manners(system)))
    )
    # Small models follow a worked example far better than a rule (the play-test).
    example_text = str(PROMPT["narrate_example"]).replace("{{example}}", example)
    # The play-test: a whole novel, acting and speaking for the person's character.
    length = str(PROMPT["narrate_length"]).replace("{{seat_name}}", seat_name) + " " + str(PROMPT["narrate_continue"])
    # No [location:] line: the banner's place is server truth (map_step's seat_location; the operator,
    # 2026-11-21: "it cited the old location").
    markup = str(PROMPT["narrate_markup"])
    # Their pronouns, kept to (Pronouns.py): only when someone has them, so a cast with none reads as before.
    pronouns = pronoun_rule([*voiced, *([persona] if persona is not None else [])])
    rule = f"{rule} {pronouns}" if pronouns else rule
    return f"{rule} {seat_rule} {length} {PROMPT['narrate_targets']} {markup}\n{example_text}"


def forbid_text(forbid: Mapping[str, Any] | None) -> str:
    """A regeneration's forbidden span, with whom it wrote for; nothing without one."""
    # A canon warning on the last answer (the operator, 2026-11-22: "should be used to correct the AI").
    note = str((forbid or {}).get("note") or "").strip()
    if (forbid or {}).get("reason") == "canon" and note:
        return str(PROMPT["canon_prompt"]).replace("{{note}}", note)
    # The story checks found the last answer contradicting the game: wounds, inventory, secrets, place, outcomes,
    # tone, or a person's invariants (StoryChecks.py; the operator, 2026-11-28).
    if (forbid or {}).get("reason") == "story" and note:
        return str(PROMPT["story_retry"]).replace("{{note}}", note)
    # The reply rolled dice itself (Mechanics.py): mechanics are the table's or the VTT's.
    if (forbid or {}).get("reason") == "mechanics" and note:
        return str(PROMPT["mechanics_retry"]).replace("{{note}}", note)
    # The table GM answered in someone else's voice (TableVoice.py).
    if (forbid or {}).get("reason") in ("table_voice", "story_voice") and note:
        return str(TABLE["voice"]["retry_prompt"]).replace("{{note}}", note)
    # What a replay retold (VoiceGuard.py replay_of; the operator, 2026-11-22: "Lots of repetition").
    spans = [str(span).strip() for span in (forbid or {}).get("spans") or [] if str(span).strip()]
    if spans:
        return str(PROMPT["replay_prompt"]).replace("{{spans}}", " ".join(f"\u00ab{span}\u00bb" for span in spans))
    if not forbid or not str(forbid.get("span") or "").strip():
        return ""
    names = ", ".join(str(name) for name in forbid.get("names") or [])
    return str(PROMPT["forbid_prompt"]).replace("{{names}}", names).replace("{{span}}", str(forbid["span"]).strip())


def assemble_prompt(
    characters: Sequence[Mapping[str, Any]],
    speaker_id: str,
    persona: Mapping[str, Any] | None,
    author_note: str,
    history: Sequence[Mapping[str, Any]],
    context_tokens: int,
    max_tokens: int,
    lore: Mapping[str, Any] | None = None,
    mode: str = "reply",
    layout: Sequence[Mapping[str, Any]] | None = None,
    system_prompt: str = "",
    summary: str = "",
    regex: Sequence[Mapping[str, Any]] = (),
    objective: str = "",
    data_bank: str = "",
    safety: Mapping[str, Any] | None = None,
    table_notes: Sequence[Mapping[str, Any]] | None = None,
    frame: Mapping[str, Any] | None = None,
    scenario: Mapping[str, Any] | None = None,
    memories: str = "",
    macros: Mapping[str, Any] | None = None,
    template: Mapping[str, Any] | None = None,
    group_modes: Mapping[str, Any] | None = None,
    injections: Sequence[Mapping[str, Any]] = (),
    forbid: Mapping[str, Any] | None = None,
    party: str = "",
    style: str = "",
    scene: str = "",
    narrate_wide: bool = False,
    naming: Sequence[Mapping[str, Any]] = (),
) -> Assembled:
    narrating = mode == "narrate"
    # Narrating (A20), the GM speaks: no character is the speaker, and every character is named.
    speaker = (
        {
            key: ""
            for key in (
                "id",
                "description",
                "personality",
                "scenario",
                "example_messages",
                "system_prompt",
                "post_history_instructions",
            )
        }
        | {"name": PROMPT["narrator_name"]}
        if narrating
        else next((character for character in characters if character["id"] == speaker_id), None)
    )
    if speaker is None:
        raise ValueError("The speaker must be one of the chat's characters")
    user_name = persona["name"] if persona is not None else DEFAULT_USER_NAME
    names = {"char": speaker["name"], "user": user_name}
    # Every macro in the prompt (audit gap 1), filled in order, the variables carried from one to the
    # next. ``macros`` holds what they read beyond the names (MacroContext's other fields).
    given = dict(macros or {})
    variables = {"local": dict(given.pop("local", {}) or {}), "global": dict(given.pop("global_", {}) or {})}

    def fill(text: str, as_: Mapping[str, str] | None = None) -> str:
        filled = expand_all(
            text,
            MacroContext(names=as_ or names, local=variables["local"], global_=variables["global"], **given),
        )
        variables["local"], variables["global"] = filled.local, filled.global_
        text_out: str = filled.text
        return text_out

    names_by_id = named_by_id(characters, persona)
    group = len(characters) > 1 or narrating
    story = set(PROMPT["story_channels"])

    sections: Mapping[str, str] = (lore or {}).get("sections", {})
    arranged = {section["id"]: section for section in prompt_layout(layout)}
    order = prompt_order(layout)

    def kept(id_: str, text: str) -> str:
        section = arranged[id_]
        return _capped(fill(text), section["max_tokens"]) if section["enabled"] else ""

    if system_prompt.strip():
        main = system_prompt
    elif narrating:
        ruled = narrate_rule(
            persona, characters, (group_modes or {}).get("multi_actor") is False, (frame or {}).get("system")
        )
        if narrate_wide:
            # No one was chosen to act next (three undecided turns): the narrator carries the moment.
            ruled = f"{ruled} {PROMPT['narrate_wide']}"
        # The play-test: an in-character line was answered with an apology for being cut off.
        narrate = " ".join(part for part in (PROMPT["narrate_prompt"], PROMPT["in_character"], ruled) if part)
        main = "\n\n".join(part for part in (narrate, gm_style_text(frame), open_hooks_text(frame)) if part)
    else:
        main = speaker["system_prompt"] if speaker["system_prompt"].strip() else PROMPT["default_system_prompt"]
        # Nobody speaks for anyone else: every other voice at the table, by name and look; and it stays
        # in character.
        ruled = cast_rule(PROMPT["voice_cast"], persona, characters, speaker["id"])
        # Structured lines (PlayerLines.py): each of the speaker's items on a line of its own.
        # Grounded state: act only on what the speaker knows and feels (the operator's barkeep).
        grounding = (PROMPT["voice_lines"], PROMPT["voice_grounding"])
        main = " ".join(part for part in (main, PROMPT["in_character"], ruled, *grounding) if part)
    # The narrator sliders' lines (NarratorStyle.py): length, and the narrator's tone.
    if style.strip():
        main = f"{main}\n\n{style.strip()}"
    # A regeneration after the voice guard caught a span (VoiceGuard.py): it's forbidden, by name.
    forbidden = forbid_text(forbid)
    if forbidden:
        main = f"{main}\n\n{forbidden}"
    # The narrator reads every character, in brief: each one's description with its own name filled in.
    cast_text = "\n".join(
        [PROMPT["cast_heading"]]
        + [
            f"- {character['name']}: "
            + fill(character["description"].strip(), {"char": character["name"], "user": user_name})
            for character in characters
            if character["description"].strip()
        ]
    )
    # A group's joined cards and its own scenario (audit gap 6).
    modes = group_modes or {}
    in_group = len(characters) > 1
    joining = in_group and not narrating and modes.get("card_mode") == "join"
    group_scenario = str(modes.get("scenario") or "").strip() if in_group else ""

    def member_card(character: Mapping[str, Any]) -> str:
        own = {"char": character["name"], "user": user_name}
        parts = [
            part
            for part in (
                character["description"].strip(),
                f"{{{{char}}}}'s personality: {character['personality']}" if character["personality"].strip() else "",
                "" if group_scenario or not character["scenario"].strip() else f"Scenario: {character['scenario']}",
            )
            if part
        ]
        if not parts:
            return ""
        prefix = modes.get("join_prefix")
        suffix = modes.get("join_suffix")
        affixed = [
            GROUP_SETTINGS["join_prefix"] if prefix is None else str(prefix),
            *parts,
            GROUP_SETTINGS["join_suffix"] if suffix is None else str(suffix),
        ]
        return "\n".join(fill(part, own) for part in affixed if part.strip())

    # The persona's description where it's placed (audit gap 9); in the persona section by default.
    persona_line = (
        f"{{{{user}}}}: {persona['description']}" if persona is not None and persona["description"].strip() else ""
    )
    persona_at = str((persona or {}).get("description_position") or "prompt")
    texts = {
        "main": main,
        "safety": safety_text(safety),
        "table_notes": table_notes_text(table_notes),
        "campaign": frame_text(frame),
        # The GM's view (secrets, the beats to come) is the narrator's alone: a character voice read it out (build96's
        # Tavern Start, the GM seat: Brannoc speaking the scenario's character briefings).
        "running_scenario": scenario_text(scenario) if narrating else "",
        "lore_before_char": sections.get("before_char", ""),
        "description": "\n\n".join(card for card in (member_card(character) for character in characters) if card)
        if joining
        else "\n\n".join(part for part in (cast_text, party, scene) if part.strip())
        if narrating
        and (party.strip() or scene.strip() or any(character["description"].strip() for character in characters))
        else "\n\n".join(part for part in (speaker["description"], party, scene) if part.strip()),
        "personality": f"{{{{char}}}}'s personality: {speaker['personality']}"
        if not joining and speaker["personality"].strip()
        else "",
        "scenario": f"Scenario: {group_scenario}"
        if group_scenario
        else f"Scenario: {speaker['scenario']}"
        if not joining and speaker["scenario"].strip()
        else "",
        "lore_after_char": sections.get("after_char", ""),
        "persona": persona_line if persona_at == "prompt" else "",
        "lore_before_example": sections.get("before_example", ""),
        "examples": f"Example dialogue:\n{speaker['example_messages']}" if speaker["example_messages"].strip() else "",
        "lore_after_example": sections.get("after_example", ""),
        # The data bank's retrieved notes (A41, DataBank.py), as one section.
        "data_bank": data_bank,
        # The chat's older lines recalled by meaning (A19, Remembering.py), as one section.
        "memories": memories,
        "summary": PROMPT["summary_prefix"] + summary if summary.strip() else "",
    }
    story_system = _story_system(template, texts, order, fill, speaker, persona, sections)
    core = story_system if story_system is not None else _system_text(texts, order, fill)

    # The chat's /inject injections at the start and end of the system prompt (audit gap 5).
    def injected(position: str) -> str:
        return "\n\n".join(
            fill(str(injection["text"]))
            for injection in injections
            if injection.get("position") == position and str(injection.get("text") or "").strip()
        )

    before, after_system = injected("before"), injected("after")
    system = {"role": "system", "content": "\n\n".join(part for part in (before, core, after_system) if part)}
    block = "\n".join(
        part.strip()
        for part in (sections.get("before_an", ""), kept("author_note", author_note), sections.get("after_an", ""))
        if part.strip()
    )
    note = fill(
        "\n".join(
            part
            for part in (
                persona_line if persona_at == "note_top" else "",
                block,
                persona_line if persona_at == "note_bottom" else "",
            )
            if part
        )
    )
    inserts: list[tuple[int, dict[str, str]]] = (
        [(PROMPT["author_note_depth"], {"role": "system", "content": note})] if note else []
    )
    # The speaker's Character's Note (gap 7); the narrator has none.
    card_note = None if narrating else character_note(speaker)
    if card_note is not None:
        inserts.append((card_note["depth"], {"role": card_note["role"], "content": fill(card_note["content"])}))
    if persona_at == "depth" and persona_line:
        depth = (persona or {}).get("description_depth")
        inserts.append(
            (
                depth if isinstance(depth, int) else PERSONA["default_depth"],
                {"role": (persona or {}).get("description_role") or "system", "content": fill(persona_line)},
            )
        )
    inserts += [
        (insert["depth"], {"role": insert["role"], "content": fill(insert["content"])})
        for insert in (lore or {}).get("at_depth", [])
    ]
    if objective.strip():
        # The chat's current task (A53), a system line at its depth.
        task = fill(PROMPT["objective_prompt"].replace("{{task}}", objective.strip()))
        inserts.append((PROMPT["objective_depth"], {"role": "system", "content": task}))
    # The chat's /inject injections placed in the history (audit gap 5), each at its depth.
    for injection in injections:
        if injection.get("position") == "chat" and str(injection.get("text") or "").strip():
            inserts.append(
                (int(injection["depth"]), {"role": str(injection["role"]), "content": fill(str(injection["text"]))})
            )
    # The person's own prompts placed in the history (audit gap 3), each at its depth.
    for entry in order:
        if "content" in entry and entry["enabled"] and entry["position"] == "depth":
            content = _capped(fill(entry["content"]), entry["max_tokens"])
            if content:
                inserts.append((entry["depth"], {"role": entry["role"], "content": content}))
    instructions = kept("post_history", speaker["post_history_instructions"])
    # A roll the narrator answers is told as it fell (build96's Tavern Start: "Brannoc attacks Sister Maelis Varn: hit,
    # 7 damage" was answered "The half-orc dockhand's fists are still clenched"; a missed headbutt was told as a hit):
    # the roll is named again right after the story, not left to a system line mid-history.
    newest = next((turn for turn in reversed(history) if turn["channel"] in story and _read(turn)), None)
    if narrating and newest is not None and newest["channel"] == "roll" and str(newest["content"]).strip():
        rolled_line = str(newest["content"]).strip()
        # What the roll did, said plainly first (contract prompt.$roll_outcome).
        told = (
            str(PROMPT["roll_told"])
            .replace("{{outcome}}", roll_outcome(rolled_line))
            .replace("{{roll}}", roll_quoted(rolled_line))
        )
        # A blow on the seat is the player's to answer (contract prompt.$roll_seat).
        seat_name = str(persona["name"]).strip() if persona is not None and persona.get("name") else ""
        # Told as what the world does, never the seat trying again (contract prompt.$roll_world).
        if seat_name:
            told += str(PROMPT["roll_world"]).replace("{{seat_name}}", seat_name)
        roll_text = rolled_line.removeprefix("[Roll]").strip()
        seats_roll = bool(seat_name) and roll_text.startswith(seat_name)
        # Only a roll on the seat gets the seat's clause; any other says no blow answers it (contract
        # prompt.$roll_unanswered).
        if seat_name and not seats_roll and seat_name in roll_text:
            told += str(PROMPT["roll_seat"]).replace("{{seat_name}}", seat_name)
        else:
            told += str(PROMPT["roll_unanswered"])
        # The seat's own check is told up to what it found (contract prompt.$roll_seat_check).
        if seat_name and roll_text.startswith(f"{seat_name}:"):
            told += str(PROMPT["roll_seat_check"]).replace("{{seat_name}}", seat_name)
        instructions = f"{instructions}\n\n{told}" if instructions else told
    elif narrating and newest is not None and _own_line(newest, persona) and str(newest["content"]).strip():
        # The person's act is done and the narrator tells what comes of it (contract prompt.$act_told): with no roll
        # after it, the narrator refused it, asked the player, or described the room and stopped. In narrative play
        # (and with no campaign) what the line says they do worked; what it says they try or attempt is open (the
        # operator, 2026-12-13: "'Stabs' means it succeeds... 'Attempts to stab' allows for the interjection"); a ruled
        # campaign leaves a plain act to fair judgement.
        judged = (frame or {}).get("resolution_mode") in ("mechanical", "hybrid")
        attempted = re.search(str(PROMPT["attempt_words"]), str(newest["content"]), re.IGNORECASE) is not None
        told = (
            str(PROMPT["act_tried" if attempted else "act_told_ruled" if judged else "act_done"])
            .replace("{{name}}", str(user_name))
            .replace("{{line}}", " ".join(str(newest["content"]).split()))
        )
        instructions = f"{instructions}\n\n{told}" if instructions else told
    elif (rolled := _round_roll(history, story, persona)) is not None:
        # Every speaker after a roll in the round is held to it (contract prompt.$roll_stands): after a failed lockpick
        # Mira's own line had the lock click open (the scen196 audit, 2026-12-13).
        stands = str(PROMPT["roll_stands"]).replace("{{roll}}", rolled)
        instructions = f"{instructions}\n\n{stands}" if instructions else stands
    # "Start reply with" (audit gap 3): the reply's opening, as the last message (not when continuing).
    prefill = "" if mode == "continue" else fill(prefill_of(layout))
    after = [{"role": "system", "content": instructions}] if instructions else []
    if mode == "impersonate":
        after.append({"role": "system", "content": fill(PROMPT["impersonate_prompt"])})
    if mode == "continue":
        # Continuing (audit gap 3): a nudge not to repeat what's there, just before the message carried on.
        after.append({"role": "system", "content": fill(PROMPT["continue_nudge"])})
    if prefill:
        after.append({"role": "assistant", "content": prefill})
    # An X-carded turn (A25) stays in the chat but out of what the model reads.
    story_turns = [turn for turn in history if turn["channel"] in story and _read(turn)]
    # The table's own words in a story line are never read back as story (without_table_lines, the store's rule): old
    # lines saved before that rule taught the narrator the roll's form, and it wrote "[Roll] Quentin Ashford attempts to
    # stab Silas Marr: Attack roll (medium), DC 15. ..." and its result as its own lines (the operator, 2026-12-13).
    story_turns = [kept for kept in (_story_only(turn) for turn in story_turns) if kept is not None]
    # Prompt-only regex scripts (A33) rewrite what the model reads, by each turn's depth (0 = newest).
    placements = {"user": "user_input", "character": "ai_output"}
    story_turns = [
        {
            **turn,
            "content": apply_regex(
                turn["content"], regex, placements[turn["role"]], "prompt", len(story_turns) - 1 - index
            ),
        }
        if turn["role"] in placements
        else turn
        for index, turn in enumerate(story_turns)
    ]
    turns = [
        _history_message(
            turn,
            speaker["id"],
            names_by_id,
            group,
            names["user"],
            narrating,
            bool(template and template.get("include_names")),
        )
        for turn in story_turns
    ]
    # Whom the party knows only by sight (Naming.py) the whole prompt names by how they look: the story read
    # back with its "Name (to ...)" heads, the cast and narrator rules, every card and lore entry. The model
    # can't leak a name it never saw. The speaker knows their own.
    own = names_by_id.get(speaker["id"], "").strip().lower()
    seen = [{**one, "known": True} if str(one.get("name") or "").strip().lower() == own else one for one in naming]
    if seen:

        def sighted(message: dict[str, str]) -> dict[str, str]:
            return {**message, "content": shown_text(message["content"], seen)}

        system, turns, after = sighted(system), [sighted(one) for one in turns], [sighted(one) for one in after]
        inserts = [(depth, sighted(message)) for depth, message in inserts]
    # The narrator voices everyone, so it holds the names the party hasn't learned, to be said only in speech when
    # the moment gives one (contract naming; the operator, 2026-11-26: name discovery).
    hidden = hidden_names(seen, str(CONTRACT["naming"]["hidden"])) if narrating and seen else ""
    if hidden:
        system = {**system, "content": f"{system['content']}\n\n{hidden}"}

    budget = context_tokens - max_tokens
    used = sum(estimate_tokens(message) for message in [system, *after, *(message for _depth, message in inserts)])
    start = len(turns)
    for index in range(len(turns) - 1, -1, -1):
        cost = used + estimate_tokens(turns[index])
        if cost > budget:
            break
        used = cost
        start = index
    window = turns[start:]
    placed: list[dict[str, str]] = []
    for index in range(len(window) + 1):
        placed += [message for depth, message in inserts if max(0, len(window) - depth) == index]
        if index < len(window):
            placed.append(window[index])
    with_variables = variables if macros is not None else None
    if mode == "continue" and placed and placed[-1]["role"] == "assistant":
        return Assembled(
            messages=[system, *_closed(placed[:-1], after), placed[-1]],
            dropped=start,
            variables=with_variables,
            prefill=prefill or None,
        )
    # A group or narrated turn whose history ends on the speaker's own line gets SillyTavern's group nudge, so there is
    # a turn to answer
    # (run104's brakka-narrative, chat 5b02e049, 2026-12-06: a narration asked after the narrator's own "The storm
    # doors are unlocked." ended on it, and the story model wrote "Unknown." some 12,700 times).
    if group and mode not in ("impersonate", "continue") and window and window[-1]["role"] == "assistant":
        cue = {"role": "system", "content": fill(PROMPT["group_nudge"])}
        tail = after[-1:] if prefill and after and after[-1]["role"] == "assistant" else []
        after = [*after[: len(after) - len(tail)], cue, *tail]
    return Assembled(
        messages=[system, *_closed(placed, after)], dropped=start, variables=with_variables, prefill=prefill or None
    )


def _closed(placed: Sequence[dict[str, str]], after: Sequence[dict[str, str]]) -> list[dict[str, str]]:
    """The history with the closing instructions said inside the person's turn (contract prompt.$closing). The story
    model's template (Mistral V7 Tekken, read from the served chat_template.jinja by Self Hosted AI, 2026-12-13) wraps
    a system message in place, so a closing system message put the reply after [/SYSTEM_PROMPT] instead of after
    [/INST], where it was trained to start; told inside the last [INST] turn, the stab turn's act was told 12 times in
    12, against 9 as a closing system message. History lines (a roll's own line) stay where they are."""
    said = [str(message["content"]).strip() for message in after if message["role"] == "system"]
    rest = [message for message in after if message["role"] != "system"]
    said = [one for one in said if one]
    if not said:
        return [*placed, *rest]
    closing = str(PROMPT["closing"]).replace("{{instructions}}", "\n\n".join(said))
    if placed and placed[-1]["role"] == "user":
        last = placed[-1]
        return [*placed[:-1], {**last, "content": f"{last['content']}\n\n{closing}"}, *rest]
    return [*placed, {"role": "user", "content": closing}, *rest]


def summary_prompt(
    characters: Sequence[Mapping[str, Any]],
    persona: Mapping[str, Any] | None,
    history: Sequence[Mapping[str, Any]],
    context_tokens: int,
    max_tokens: int,
) -> Assembled:
    """What a model is asked to summarise a branch (A19): the contract's instruction, then the
    story so far as one transcript, every turn named. Out-of-character talk stays out; when the
    transcript outgrows the window, its oldest turns are dropped."""
    user_name = persona["name"] if persona is not None else DEFAULT_USER_NAME
    names_by_id = named_by_id(characters, persona)
    lines = []
    for turn in history:
        if turn["channel"] not in PROMPT["story_channels"] or not _read(turn):
            continue
        if turn["role"] == "user":
            name = user_name
        elif turn["role"] == "character":
            name = names_by_id.get(turn["speaker_character_id"] or "", NARRATOR)
        else:
            name = NARRATOR
        lines.append(f"{name}: {turn['content']}")
    instruction = {"role": "system", "content": PROMPT["summarize_prompt"]}
    budget = context_tokens - max_tokens - estimate_tokens(instruction) - PROMPT["message_overhead_tokens"]
    kept = len(lines)
    used = 0
    for index in range(len(lines) - 1, -1, -1):
        # A line costs its characters and the newline joining it.
        cost = used + math.ceil((len(lines[index]) + 1) / PROMPT["characters_per_token"])
        if cost > budget:
            break
        used = cost
        kept = index
    return Assembled(messages=[instruction, {"role": "user", "content": "\n".join(lines[kept:])}], dropped=kept)


def translate_prompt(text: str, language: str) -> list[dict[str, str]]:
    """What a model is asked to translate ``text`` into ``language`` (A43)."""
    return [
        {"role": "system", "content": PROMPT["translate_prompt"].replace("{{language}}", language)},
        {"role": "user", "content": text},
    ]


def table_gm_prompt(
    characters: Sequence[Mapping[str, Any]],
    persona: Mapping[str, Any] | None,
    history: Sequence[Mapping[str, Any]],
    context_tokens: int,
    max_tokens: int,
    summary: str = "",
    safety: Mapping[str, Any] | None = None,
    table_notes: Sequence[Mapping[str, Any]] | None = None,
    frame: Mapping[str, Any] | None = None,
    forbid: Mapping[str, Any] | None = None,
) -> Assembled:
    """What the table GM reads to answer the players out of character (A11, A20). The system text:
    the contract's GM prompt, the safety tools, the table notes, the summary and the last few story
    turns (named, X-carded ones left out), for reference only. Then the table talk (``ooc`` and
    ``gm``) as the conversation: the players' lines as the user's, named, and the GM's (a narrator on
    the ``gm`` channel) as the assistant's. The oldest table talk is dropped to fit."""
    user_name = persona["name"] if persona is not None else DEFAULT_USER_NAME
    names_by_id = named_by_id(characters, persona)

    def named(turn: Mapping[str, Any]) -> str:
        if turn["role"] == "user":
            return user_name
        if turn["role"] == "character":
            return str(names_by_id.get(turn["speaker_character_id"] or "", NARRATOR))
        return NARRATOR

    story = [turn for turn in history if turn["channel"] in PROMPT["story_channels"] and _read(turn)]
    recent = [f"{named(turn)}: {turn['content']}" for turn in story[-TABLE["recent_story_turns"] :]]
    parts = [
        TABLE["gm_prompt"],
        TABLE["note_prompt"],
        gm_style_text(frame),
        open_hooks_text(frame),
        safety_text(safety),
        table_notes_text(table_notes),
        PROMPT["summary_prefix"] + summary if summary.strip() else "",
        "\n".join([TABLE["recent_story_heading"], *recent]) if recent else "",
        # How to answer, last before a retry's note: after the story, the story went on (contract table.$answer_prompt).
        TABLE["answer_prompt"],
        # A retry after the voice guard caught the last answer's voice (TableVoice.py).
        forbid_text(forbid),
    ]
    system = {"role": "system", "content": "\n\n".join(part.strip() for part in parts if part.strip())}
    talk = [
        {"role": "assistant", "content": turn["content"]}
        if turn["role"] == "narrator" and turn["channel"] == "gm"
        else {"role": "user", "content": f"{named(turn)}: {turn['content']}"}
        for turn in history
        if turn["channel"] in ("ooc", "gm")
    ]
    budget = context_tokens - max_tokens - estimate_tokens(system)
    kept = len(talk)
    used = 0
    for index in range(len(talk) - 1, -1, -1):
        cost = used + estimate_tokens(talk[index])
        if cost > budget:
            break
        used = cost
        kept = index
    return Assembled(messages=[system, *talk[kept:]], dropped=kept)


EXPRESSION = CONTRACT["expression"]


def expression_prompt(line: str, options: Sequence[str]) -> list[dict[str, str]]:
    """What a model is asked to name a line's feeling (A4), choosing only from ``options``."""
    return [
        {"role": "system", "content": EXPRESSION["prompt"].replace("{{options}}", ", ".join(options))},
        {"role": "user", "content": line},
    ]


def pick_option(answer: str, options: Sequence[str]) -> str | None:
    """The option a decision model's answer names: the first option, in the answer's order, whose
    word appears in it (ignoring case); none when it names none. A model never invents one."""
    words = re.findall(r"[^\W_]+", answer.lower())
    by_word = {option.lower(): option for option in options}
    return next((by_word[word] for word in words if word in by_word), None)


PICTURE = CONTRACT["picture"]


def scene_picture_prompt(
    characters: Sequence[Mapping[str, Any]],
    persona: Mapping[str, Any] | None,
    history: Sequence[Mapping[str, Any]],
    asked: str = "",
) -> str:
    """What an image model is asked to draw (A30): the person's own words, or the last story turns
    (named; table talk and X-carded turns left out) as a scene, cut to the contract's length."""
    if asked.strip():
        return asked.strip()[: PICTURE["prompt_characters"]]
    user_name = persona["name"] if persona is not None else DEFAULT_USER_NAME
    names_by_id = named_by_id(characters, persona)
    story = [turn for turn in history if turn["channel"] in PROMPT["story_channels"] and _read(turn)]

    def named(turn: Mapping[str, Any]) -> str:
        if turn["role"] == "user":
            return user_name
        if turn["role"] == "character":
            return str(names_by_id.get(turn["speaker_character_id"] or "", NARRATOR))
        return NARRATOR

    scene = " ".join(
        f"{named(turn)}: {split_reasoning(turn['content'])[1]}" for turn in story[-PICTURE["scene_turns"] :]
    )
    return str(PICTURE["scene_prefix"] + scene)[: int(PICTURE["prompt_characters"])]


def portrait_picture_prompt(character: Mapping[str, Any], asked: str = "") -> str:
    """What an image model is asked for a character's portrait: the person's own words, or the
    character's name and description, cut to the contract's length."""
    if asked.strip():
        return asked.strip()[: PICTURE["prompt_characters"]]
    filled = expand_macros(
        str(character.get("description") or ""), {"char": character["name"], "user": DEFAULT_USER_NAME}
    )
    description = " ".join(filled.split())
    text = PICTURE["portrait_prefix"] + character["name"] + (f". {description}" if description else "")
    return str(text)[: int(PICTURE["prompt_characters"])]


def background_picture_prompt(
    characters: Sequence[Mapping[str, Any]],
    persona: Mapping[str, Any] | None,
    history: Sequence[Mapping[str, Any]],
    scenario: str,
    asked: str = "",
) -> str:
    """What an image model is asked for a chat's background: the person's own words, else the
    chat's scenario, else the last story turns, as a place with no one in it."""
    if asked.strip():
        return asked.strip()[: PICTURE["prompt_characters"]]
    setting = " ".join(scenario.split())
    place = setting if setting else scene_picture_prompt(characters, persona, history)[len(PICTURE["scene_prefix"]) :]
    return str(PICTURE["background_prefix"] + place)[: int(PICTURE["prompt_characters"])]
