# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chats and their generation, on the framework's records (CRUD routes, ETag/If-Match on every
write): the same resources, fields and rules as the lite edition's (client/src/lib/rpgRecords.ts,
client/src/lib/generate.ts).

- ``/v1/chat``: a conversation with characters the owner has, its persona, preset, model and
  author's note.
- ``/v1/chat_message``: a turn in one of the owner's chats. Its alternatives are ``swipes``, the
  shown one ``swipe_index``; ``parent_id`` branches the chat. Listed by ``?chat_id=``. Deleting
  one deletes its branch.
- ``/v1/generation_preset``: sampler settings, inside the contract's ranges.
- ``/v1/model_endpoint``: an OpenAI-compatible endpoint the person brings. Its API key is
  write-only and encrypted at rest; answers say only whether one is set.

Actions on ``/v1/ai_chat``:

- ``POST /generate``: a character's next reply, streamed as server-sent events (``delta``,
  ``done``, ``error``). Out-of-character table talk never reaches the model.
"""

import asyncio
import inspect
import json
import pickle
import random
import re
import time
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, ClassVar

import httpx
from fastapi import HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel as PlainModel
from pydantic import Field, field_validator, model_validator
from zephyrex.extensions.AbstractExtensionProvider import loaded_ability
from zephyrex.extensions.ai_campaign.BLL_AI_Campaign import (  # type: ignore[import-not-found]
    CampaignFrameManager,
    ScenarioManager,
    frame_for,
    frame_of,
    scenario_of,
)

# Resolve only at runtime, through the extensions namespace path.
from zephyrex.extensions.ai_campaign.SceneLocation import scene_location  # type: ignore[import-not-found]
from zephyrex.extensions.ai_character.BLL_AI_Character import (  # type: ignore[import-not-found]
    CharacterExpressionManager,
    CharacterManager,
    PersonaManager,
    _avatar,
    _tags,
    not_yours,
)
from zephyrex.extensions.ai_character.Contract import (  # type: ignore[import-not-found]
    CHAT_MODES,
    CONTRACT,
    LIMITS,
    MESSAGE_CHANNELS,
    MESSAGE_ROLES,
    PRESET_DEFAULTS,
    PROMPT,
    SAMPLER_RANGES,
)
from zephyrex.extensions.ai_chat.Abilities import call_ability  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.ActionLines import (  # type: ignore[import-not-found]
    ACTIONS,
    action_lines,
    short_names,
)
from zephyrex.extensions.ai_chat.CampaignFraming import frame_from_framing  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Clarify import (  # type: ignore[import-not-found]
    clarify_need,
    clarify_questions,
    should_ask,
)
from zephyrex.extensions.ai_chat.DataBank import data_bank_text, wiki_document_texts  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Decide import (  # type: ignore[import-not-found]
    DECIDE_BACKGROUND,
    ask_decider_detailed,
)
from zephyrex.extensions.ai_chat.Dispositions import (  # type: ignore[import-not-found]
    apply_stances,
    parse_status,
    scene_state,
)
from zephyrex.extensions.ai_chat.ExtraBody import (  # type: ignore[import-not-found]
    extra_body_problem,
    extra_headers_problem,
    with_extra_body,
    with_extra_headers,
)
from zephyrex.extensions.ai_chat.Gen import gen_messages  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Group import group_stops  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.GroupSettings import group_settings_problem  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Injections import injections_problem  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Instruct import (  # type: ignore[import-not-found]
    active_template,
    instruct_stops,
    render_instruct,
)
from zephyrex.extensions.ai_chat.LineLabels import (  # type: ignore[import-not-found]
    held,
    label_chunks,
    message_lines,
    read_labels,
)
from zephyrex.extensions.ai_chat.Lore import activate_lore  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.MapStep import (  # type: ignore[import-not-found]
    NEW_PLACE,
    banner_due,
    departures,
    map_questions,
    movers,
    new_place_name,
    scene_changes,
    scene_questions,
    scene_text,
    seat_place,
    sure_moves,
    unsure_moves,
)
from zephyrex.extensions.ai_chat.Mechanics import invented_rolls  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Memory import story_lines  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Naming import (  # type: ignore[import-not-found]
    described_people,
    descriptions,
    seen_by_description,
)
from zephyrex.extensions.ai_chat.Naming import shown_text as sighted_text
from zephyrex.extensions.ai_chat.NarratorStyle import (  # type: ignore[import-not-found]
    NARRATOR_STYLE,
    may_narrate,
    narrator_endpoint,
    style_problem,
    style_tuning,
    traits_of,
    traits_problem,
)
from zephyrex.extensions.ai_chat.NativeApis import (  # type: ignore[import-not-found]
    NATIVE_APIS,
    native_model_ids,
    native_models_request,
    native_request,
    openai_payload,
)
from zephyrex.extensions.ai_chat.NpcAuthor import (  # type: ignore[import-not-found]
    NPC_AUTHOR,
    beat_tag,
    credited_speaker,
    known_people,
    npc_entry,
    npc_figures,
    npc_writing,
    speaking_figures,
)
from zephyrex.extensions.ai_chat.OutputFlags import (  # type: ignore[import-not-found]
    carried,
    checked_flags,
    merged,
    table_lines,
    with_flag,
)
from zephyrex.extensions.ai_chat.OutputFlags import found as checks_found
from zephyrex.extensions.ai_chat.Party import (  # type: ignore[import-not-found]
    one_line,
    party_briefing,
    party_of,
    party_text,
)
from zephyrex.extensions.ai_chat.Play import (  # type: ignore[import-not-found]
    ai_cast,
    session_start_index,
    sessions_summary,
)
from zephyrex.extensions.ai_chat.PlayerLines import (  # type: ignore[import-not-found]
    PLAYER_LINES,
    company_lines,
    line_speaker,
    location_line,
    meta_lines,
    parse_player_lines,
    story_form,
    strip_markup,
)
from zephyrex.extensions.ai_chat.Prompt import (  # type: ignore[import-not-found]
    DEFAULT_USER_NAME,
    assemble_prompt,
    background_picture_prompt,
    estimate_tokens,
    expression_prompt,
    frame_text,
    pick_option,
    portrait_picture_prompt,
    scene_picture_prompt,
    split_reasoning,
    story_text,
    summary_prompt,
    table_gm_prompt,
    translate_prompt,
)
from zephyrex.extensions.ai_chat.Pronouns import with_pronouns  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Reformat import (  # type: ignore[import-not-found]
    REFORMAT,
    check_questions,
    failed_checks,
    faithful,
    grounded,
    label_questions,
    labels_from_answers,
    prose_parts,
    reformat_items,
    reformat_request,
    rendered_runs,
    without_name_scraps,
)
from zephyrex.extensions.ai_chat.Regex import compile_find  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Remembering import forget_chat, memories_for  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.RollDecision import (  # type: ignore[import-not-found]
    DECIDE_ROLL,
    advantage_pick,
    advantage_question,
    attempt_stands,
    deeds_stand,
    is_attempt,
    is_speech,
    kind_tests,
    roll_pick,
    roll_questions,
    social_at_seat,
)
from zephyrex.extensions.ai_chat.Samplers import sampler_params, sampler_problem  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Search import (  # type: ignore[import-not-found]
    QUERY_CHARACTERS as SEARCH_QUERY_CHARACTERS,
)
from zephyrex.extensions.ai_chat.Search import search_context, web_search
from zephyrex.extensions.ai_chat.Speech import (  # type: ignore[import-not-found]
    SPEECH,
    audio_data_url,
    audio_type,
    cast_voice,
    narrator_voice,
    read_voices,
    speech_body,
    speech_url,
    voices_url,
)
from zephyrex.extensions.ai_chat.SpeechOptions import (  # type: ignore[import-not-found]
    manners_listed,
    prompt_manners,
    speech_manners,
)
from zephyrex.extensions.ai_chat.StatusLine import status_messages  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.StoryChecks import theft_notes  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Structured import (  # type: ignore[import-not-found]
    STRUCTURED,
    ItemStream,
    partial_items,
    retold_texts,
    run_text,
    structured_runs,
    turn_schema,
)
from zephyrex.extensions.ai_chat.SystemOrder import systems_before_last_user  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.TableVoice import (  # type: ignore[import-not-found]
    story_voice_note,
    story_voice_problem,
    table_voice_note,
    table_voice_problem,
)
from zephyrex.extensions.ai_chat.Thinking import (  # type: ignore[import-not-found]
    THINKING,
    ThinkSplitter,
    thinking_fields,
    thinking_mode,
)
from zephyrex.extensions.ai_chat.TurnDecision import (  # type: ignore[import-not-found]
    pause_question,
    present_cast,
    turn_pick,
    turn_question,
    turn_seat,
    turn_state,
)
from zephyrex.extensions.ai_chat.VoiceGuard import (  # type: ignore[import-not-found]
    VOICE_GUARD,
    paragraph_cut,
    repeat_cut,
    seat_hits,
)
from zephyrex.extensions.ai_chat.WikiReads import (  # type: ignore[import-not-found]
    activate_scene,
    advance_clock,
    campaign_documents,
    campaign_framing,
    character_sheet,
    ensure_location,
    ensure_person,
    forget_turns,
    lore_passages,
    move_person,
    move_person_to,
    naming_for,
    npc_sheet,
    npc_sheet_options,
    open_hooks,
    persons_for,
    persons_for_turn,
    place_in_scene,
    record_sightings,
    scene_now,
    scene_people,
    set_scene_background,
    test_options,
    update_person,
    world_entities_by_id,
    world_matching,
)
from zephyrex.extensions.ai_chat.WorldCast import (  # type: ignore[import-not-found]
    seat_person,
    world_cast,
    world_known_to,
)
from zephyrex.extensions.ai_chat.WorldLore import (  # type: ignore[import-not-found]
    canon_in_reach,
    wiki_campaign_of,
    world_lore_entries,
)
from zephyrex.extensions.ai_chat.WorldTick import (  # type: ignore[import-not-found]
    arrivals,
    tick_moves,
    tick_questions,
    tick_state,
)
from zephyrex.extensions.ai_lorebook.BLL_AI_Lorebook import (  # type: ignore[import-not-found]
    ChatLoreStateManager,
    LorebookManager,
)
from zephyrex.extensions.ai_memories.BLL_AI_Memories import MemoryManager
from zephyrex.lib.CustomRoute import ExposeIn, custom_route
from zephyrex.lib.EventStream import event_stream
from zephyrex.lib.Logging import logger  # loguru: reaches the journal (stdlib logging isn't wired on prod)
from zephyrex.lib.SecretEncryption import decrypt_secret, encrypt_secret
from zephyrex.lib.SharedMemo import SharedMemo
from zephyrex.logic.AbstractLogicManager import (
    AbstractBLLManager,
    ApplicationModel,
    ModelMeta,
    StringSearchModel,
    UpdateMixinModel,
)
from zephyrex.pydantic2.fastapi import RouterMixin
from zephyrex.pydantic2.fastapi.types import RouteType

# The framework's registry BaseModel, which it re-exports without declaring it.
from zephyrex.pydantic2.registry import BaseModel  # type: ignore[attr-defined]

MAX_NAME: int = LIMITS["name_characters"]
MAX_TITLE: int = LIMITS["chat_title_characters"]
MAX_CAST: int = LIMITS["characters_per_chat"]
MAX_NOTE: int = LIMITS["author_note_characters"]
MAX_MESSAGE: int = LIMITS["message_characters"]
MAX_SWIPES: int = LIMITS["swipes_per_message"]
MAX_STOPS: int = LIMITS["preset_stop_strings"]
MAX_STOP: int = LIMITS["stop_string_characters"]
MAX_URL: int = LIMITS["endpoint_url_characters"]
MAX_MODEL: int = LIMITS["model_name_characters"]
MAX_KEY: int = LIMITS["api_key_characters"]
# The stored key is encrypted, so the schema the framework re-validates it with allows the longer
# token; the person's own key is held to MAX_KEY by the manager before it is encrypted.
MAX_STORED_KEY: int = MAX_KEY * 2 + 256
MAX_BOOKS: int = LIMITS["lorebooks_per_chat"]
LORE: dict[str, Any] = CONTRACT["lore"]
LORE_SETTING_RANGES = {"scan_depth", "token_budget", "recursion_steps"}
UPSTREAM_TIMEOUT_SECONDS = 120.0


#: Who has been asked about arriving on which scene, by "chat:scene:person" (the operator, 2026-12-08), shared by every
#: worker; a departure the VTT applied clears it.
ARRIVALS_ASKED = SharedMemo("rpgai:scene-arrive-asked", ttl=12 * 3600)


def _one_of(value: Any, allowed: Sequence[str], field: str) -> Any:
    if value is not None and value not in allowed:
        raise ValueError(f"{field} is one of {', '.join(allowed)}")
    return value


def _title(value: Any) -> Any:
    if value is None:
        return None
    stripped = str(value).strip()
    if not stripped:
        raise ValueError("A title is required")
    return stripped


def _cast(ids: Any) -> Any:
    if ids is None:
        return None
    if not 1 <= len(ids) <= MAX_CAST:
        raise ValueError(f"A chat has 1 to {MAX_CAST} characters")
    if len(set(ids)) != len(ids):
        raise ValueError("A character is in a chat once")
    return ids


def _lorebook_ids(ids: Any) -> Any:
    if ids is None:
        return None
    if len(ids) > MAX_BOOKS or len(set(ids)) != len(ids):
        raise ValueError(f"At most {MAX_BOOKS} lorebooks, each once")
    return ids


_OWN_PROMPT_ID = re.compile(r"^custom:[\w-]{1,60}$", re.ASCII)
_OWN_PROMPT_KEYS = {"id", "name", "content", "role", "position", "depth", "enabled", "max_tokens"}


def _prompt_layout(layout: Any) -> Any:
    """The prompt manager's layout (A16): known sections, the person's own prompts and "start reply
    with" (audit gap 3), each at most once, as lib/rpgRecords.ts checks it."""
    if layout is None:
        return None
    low, high = PROMPT["section_token_range"]
    longest = LIMITS["card_field_characters"]
    seen: set[str] = set()
    own = 0
    for entry in layout:
        entry_id = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(entry_id, str) or entry_id in seen:
            raise ValueError("An entry has an id, and is in the layout once")
        if entry_id == "prefill":
            if set(entry) != {"id", "content", "enabled"} or not isinstance(entry["content"], str):
                raise ValueError("Start reply with is {id, content, enabled}")
            if len(entry["content"]) > longest or not isinstance(entry["enabled"], bool):
                raise ValueError(f"Start reply with is at most {longest} characters, enabled true or false")
        elif _OWN_PROMPT_ID.match(entry_id):
            own += 1
            depth = entry.get("depth")
            if (
                set(entry) != _OWN_PROMPT_KEYS
                or not isinstance(entry["name"], str)
                or len(entry["name"]) > MAX_NAME
                or not isinstance(entry["content"], str)
                or len(entry["content"]) > longest
                or entry["role"] not in ("system", "user", "assistant")
                or entry["position"] not in ("system", "depth")
                or isinstance(depth, bool)
                or not isinstance(depth, int)
                or not 0 <= depth <= PROMPT["own_prompt_depth"]
                or not isinstance(entry["enabled"], bool)
            ):
                raise ValueError(
                    "A prompt of your own is {id, name, content, role, position, depth, enabled, max_tokens}, in range"
                )
        elif entry_id in PROMPT["sections"]:
            if set(entry) != {"id", "enabled", "max_tokens"} or not isinstance(entry["enabled"], bool):
                raise ValueError("Each section is {id, enabled, max_tokens}")
        else:
            raise ValueError("A section is a known one, a prompt of your own, or start reply with")
        if "max_tokens" in entry:
            budget = entry["max_tokens"]
            if budget is not None and (
                isinstance(budget, bool) or not isinstance(budget, int) or not low <= budget <= high
            ):
                raise ValueError(f"A section's max_tokens is null or {low} to {high}")
        seen.add(entry_id)
    if own > PROMPT["own_prompts"]:
        raise ValueError(f"At most {PROMPT['own_prompts']} prompts of your own")
    return layout


def _lore_settings(settings: Any) -> Any:
    """A chat's World Info settings; what it leaves out takes the contract's defaults."""
    if settings is None:
        return None
    allowed = LORE_SETTING_RANGES | {"case_sensitive", "match_whole_words"}
    if set(settings) - allowed:
        raise ValueError(f"lore_settings takes only {', '.join(sorted(allowed))}")
    for key in LORE_SETTING_RANGES & set(settings):
        low, high = LORE["ranges"][key]
        if not isinstance(settings[key], int) or not low <= settings[key] <= high:
            raise ValueError(f"{key} is a whole number between {low} and {high}")
    for key in {"case_sensitive", "match_whole_words"} & set(settings):
        if not isinstance(settings[key], bool):
            raise ValueError(f"{key} is true or false")
    return settings


def _swipes(swipes: Any) -> Any:
    if swipes is None:
        return None
    if not 1 <= len(swipes) <= MAX_SWIPES:
        raise ValueError(f"A message has 1 to {MAX_SWIPES} swipes")
    if any(not isinstance(swipe, str) or len(swipe) > MAX_MESSAGE for swipe in swipes):
        raise ValueError(f"A swipe is text of at most {MAX_MESSAGE} characters")
    return swipes


def _ranged(setting: str, value: Any) -> Any:
    if value is None:
        return None
    low, high = SAMPLER_RANGES[setting]
    if not low <= value <= high:
        raise ValueError(f"{setting} is between {low} and {high}")
    return value


def _stops(stops: Any) -> Any:
    if stops is None:
        return None
    if len(stops) > MAX_STOPS or any(not isinstance(stop, str) or not 1 <= len(stop) <= MAX_STOP for stop in stops):
        raise ValueError(f"At most {MAX_STOPS} stop strings of 1 to {MAX_STOP} characters")
    return stops


def _base_url(url: Any) -> Any:
    if url is not None and not str(url).startswith(("http://", "https://")):
        raise ValueError("An endpoint is an http or https URL")
    return url


# ---- chat ------------------------------------------------------------------------------


def told_lines(context: Mapping[str, Any]) -> list[str]:
    """What a turn was told that is no one's to say: the VTT's results in its story (the roll channel) and each person's
    line in the cast. A turn's line that only restates one is dropped (VoiceGuard.replay_of's ``told``; run100's
    chaos-corin, chat c4db49d3: "Sister Maelis Varn _Sister Maelis Varn holds._", and the landlady's cast line,
    "Barrel-armed landlady with a cudgel under the bar.", saved as her speech)."""
    rolls = [
        str(turn["content"])
        for turn in context.get("history") or []
        if turn.get("channel") == "roll" and not turn.get("x_carded") and not turn.get("hidden")
    ]
    persona = context.get("persona") or {}
    people = [*([persona] if persona else []), *(context.get("cast") or [])]
    lines = [str(one_line(str(person.get("description") or ""))) for person in people]
    # And each one's description whole (scen188, 2026-12-12: the wet-cloaked rivermen's, stat block and all, saved as
    # the narration).
    whole = [" ".join(str(person.get("description") or "").split()) for person in people]
    return [line for line in [*rolls, *lines, *whole] if line.strip()]


def as_seen(context: Mapping[str, Any], lines: Sequence[str]) -> list[str]:
    """The story's lines, and each again as the narrator was shown it, a stranger by how they look
    (Naming.shown_text): what a reply retells is matched in the words it saw (scen187's combat-tray, 2026-12-12: "The
    half-orc dockhand's eyes roll back in his head." retold three rounds running, unmatched against the stored "Brannoc
    Two-Fists's ...")."""
    naming = list(context.get("naming") or [])
    if not naming:
        return list(lines)
    out: list[str] = []
    for line in lines:
        shown = str(sighted_text(line, naming))
        out.extend([line, shown] if shown != line else [line])
    return out


class ChatChecks(PlainModel):
    @field_validator("injections", check_fields=False)
    @classmethod
    def _checked_injections(cls, value: Any) -> Any:
        """STscript's /inject injections (audit gap 5, Injections.py)."""
        problem = None if value is None else injections_problem(value)
        if problem is not None:
            raise ValueError(problem)
        return value

    @field_validator("narrator_style", check_fields=False)
    @classmethod
    def _checked_narrator_style(cls, value: Any) -> Any:
        """The narrator's sliders (NarratorStyle.py): each 0-1, or null for any."""
        problem = None if value is None else style_problem(value)
        if problem is not None:
            raise ValueError(problem)
        return value

    @field_validator("group_settings", check_fields=False)
    @classmethod
    def _checked_group_settings(cls, value: Any) -> Any:
        """A group's modes (audit gap 6, GroupSettings.py)."""
        problem = None if value is None else group_settings_problem(value)
        if problem is not None:
            raise ValueError(problem)
        return value

    @field_validator("variables", check_fields=False)
    @classmethod
    def _checked_variables(cls, value: Any) -> Any:
        """The chat's macro and STscript variables (audit gap 1): names to text, within the limits."""
        if value is None:
            return None
        longest = LIMITS["variable_value_characters"]
        if len(value) > LIMITS["chat_variables"] or any(
            not 1 <= len(name) <= MAX_NAME or not isinstance(text, str) or len(text) > longest
            for name, text in value.items()
        ):
            raise ValueError(
                f"At most {LIMITS['chat_variables']} variables, each named in at most {MAX_NAME} characters"
                f" and at most {LIMITS['variable_value_characters']} characters long"
            )
        return value

    @field_validator("title", check_fields=False)
    @classmethod
    def _checked_title(cls, value: Any) -> Any:
        return _title(value)

    @field_validator("tags", check_fields=False)
    @classmethod
    def _checked_tags(cls, value: Any) -> Any:
        # The same tag rules as a character's.
        return _tags(value)

    @field_validator("table_notes", check_fields=False)
    @classmethod
    def _checked_table_notes(cls, value: Any) -> Any:
        if value is None:
            return None
        if len(value) > LIMITS["table_notes"]:
            raise ValueError(f"At most {LIMITS['table_notes']} table notes")
        cleaned = []
        for note in value:
            text = note.get("text") if isinstance(note, dict) else None
            if (
                set(note) != {"kind", "text"}
                or note["kind"] not in CONTRACT["table"]["note_kinds"]
                or not isinstance(text, str)
            ):
                raise ValueError(
                    f"A table note is {{kind, text}}, kind one of {', '.join(CONTRACT['table']['note_kinds'])}"
                )
            if not text.strip() or len(text.strip()) > LIMITS["short_text_characters"]:
                raise ValueError(f"A table note is 1 to {LIMITS['short_text_characters']} characters")
            cleaned.append({"kind": note["kind"], "text": text.strip()})
        return cleaned

    @field_validator("content_rating", check_fields=False)
    @classmethod
    def _checked_rating(cls, value: Any) -> Any:
        return _one_of(value, CONTRACT["safety"]["ratings"], "content_rating")

    @field_validator("seat", check_fields=False)
    @classmethod
    def _checked_seat(cls, value: Any) -> Any:
        return _one_of(value, CONTRACT["chat_seats"], "seat")

    @field_validator("lines", "veils", check_fields=False)
    @classmethod
    def _checked_safety_items(cls, value: Any) -> Any:
        if value is None:
            return None
        cleaned = [item.strip() for item in value if isinstance(item, str)]
        if (
            len(cleaned) != len(value)
            or len(cleaned) > LIMITS["safety_items"]
            or any(not item or len(item) > LIMITS["short_text_characters"] for item in cleaned)
        ):
            raise ValueError(
                f"At most {LIMITS['safety_items']} items of 1 to {LIMITS['short_text_characters']} characters"
            )
        return cleaned

    @field_validator("objectives", check_fields=False)
    @classmethod
    def _checked_objectives(cls, value: Any) -> Any:
        if value is None:
            return None
        if len(value) > LIMITS["objectives_per_chat"]:
            raise ValueError(f"At most {LIMITS['objectives_per_chat']} objectives")
        cleaned = []
        for objective in value:
            text = objective.get("text") if isinstance(objective, dict) else None
            if (
                set(objective) != {"text", "done"}
                or not isinstance(text, str)
                or not isinstance(objective["done"], bool)
            ):
                raise ValueError("An objective is {text, done}")
            if not text.strip() or len(text.strip()) > LIMITS["short_text_characters"]:
                raise ValueError(f"An objective is 1 to {LIMITS['short_text_characters']} characters")
            cleaned.append({"text": text.strip(), "done": objective["done"]})
        return cleaned

    @field_validator("background", check_fields=False)
    @classmethod
    def _checked_background(cls, value: Any) -> Any:
        # The same rules as an avatar's.
        return _avatar(value)

    @field_validator("folder", check_fields=False)
    @classmethod
    def _checked_folder(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("mode", check_fields=False)
    @classmethod
    def _checked_mode(cls, value: Any) -> Any:
        return _one_of(value, CHAT_MODES, "mode")

    @field_validator("character_ids", check_fields=False)
    @classmethod
    def _checked_cast(cls, value: Any) -> Any:
        return _cast(value)

    @field_validator("lorebook_ids", check_fields=False)
    @classmethod
    def _checked_books(cls, value: Any) -> Any:
        return _lorebook_ids(value)

    @field_validator("lore_settings", check_fields=False)
    @classmethod
    def _checked_lore_settings(cls, value: Any) -> Any:
        return _lore_settings(value)


class ChatModel(ApplicationModel, UpdateMixinModel, metaclass=ModelMeta):
    Manager: ClassVar[type["ChatManager"]]
    title: str = Field(..., description="Title")
    mode: str = Field("character", description="character or group")
    character_ids: list[str] = Field(default_factory=list, description="Who is in it, in turn order")
    persona_id: str | None = Field(None, description="Who the person plays as (null: the default)")
    preset_id: str | None = Field(None, description="Sampler settings (null: the defaults)")
    endpoint_id: str | None = Field(None, description="The model (null: the default)")
    author_note: str = Field("", description="Read close to the end of the chat")
    lorebook_ids: list[str] = Field(default_factory=list, description="The lorebooks it reads")
    lore_settings: dict[str, Any] = Field(default_factory=dict, description="World Info settings")
    system_prompt: str = Field("", description="The chat's own system prompt (blank: the card's)")
    summary: str = Field("", description="The story so far, as the model reads it (A19)")
    tags: list[str] = Field(default_factory=list, description="Tags, for finding it in the library")
    folder: str = Field("", description="The library folder it sits in (blank: none)")
    muted_ids: list[str] = Field(default_factory=list, description="Group members left out of the turn order")
    vox_ids: list[str] = Field(
        default_factory=list, description="Cast members on vox: away from the scene, but a line can reach them"
    )
    canon_checks: bool = Field(True, description="Canon warnings on lines (off for a campaign that breaks canon)")
    narrator_style: dict[str, Any] = Field(
        default_factory=dict, description="The narrator's sliders (spice, verbosity, darkness, humour; absent: any)"
    )
    status_line: str = Field("", description="One spoiler-safe sentence on where the campaign stands")
    dispositions: dict[str, Any] = Field(
        default_factory=dict, description="Each person's stance toward each other person, with a short reason"
    )
    background: str | None = Field(None, description="A picture behind the chat (a data URL)")
    objectives: list[dict[str, Any]] = Field(
        default_factory=list, description="Its tasks in order; the first not done is put to the model"
    )
    content_rating: str | None = Field(None, description="general, teen or mature (null: none set)")
    seat: str | None = Field(
        None, description="The person's seat: player (an AI GM and an AI party) or gm (an AI party); null: a plain chat"
    )
    lines: list[str] = Field(default_factory=list, description="Never in the story, even off-screen")
    veils: list[str] = Field(default_factory=list, description="Only ever off-screen")
    table_notes: list[dict[str, Any]] = Field(
        default_factory=list, description="House rules, pacing, tone and reminders, read every turn"
    )
    campaign_id: str | None = Field(None, description="The campaign it belongs to; its frame is read every turn")
    scenario_id: str | None = Field(None, description="The scenario it runs; the GM's view of it is read every turn")
    paused: bool = Field(False, description="No story turns until the table resumes")
    variables: dict[str, str] = Field(
        default_factory=dict, description="The chat's macro and STscript variables, name to text"
    )
    group_settings: dict[str, Any] = Field(
        default_factory=dict, description="A group's modes: card mode, order, allow self, auto-reply, scenario"
    )
    injections: list[dict[str, Any]] = Field(
        default_factory=list, description="STscript's /inject injections, kept until flushed"
    )
    banner_scene_id: str | None = Field(
        None, description="The VTT scene the chat's location banner last marked (null: none yet)"
    )
    story_state: dict[str, Any] = Field(
        default_factory=dict, description="What the story checks keep: the scenario's clues revealed so far"
    )

    table_comment: ClassVar[str] = "Zephyrex RPG AI chats"

    class Create(ChatChecks, BaseModel):
        title: str = Field(..., min_length=1, max_length=MAX_TITLE)
        mode: str = "character"
        character_ids: list[str] = Field(...)
        persona_id: str | None = None
        preset_id: str | None = None
        endpoint_id: str | None = None
        author_note: str = Field("", max_length=MAX_NOTE)
        lorebook_ids: list[str] = Field(default_factory=list)
        lore_settings: dict[str, Any] = Field(default_factory=dict)
        system_prompt: str = Field("", max_length=LIMITS["chat_system_prompt_characters"])
        summary: str = Field("", max_length=LIMITS["chat_summary_characters"])
        tags: list[str] = Field(default_factory=list)
        folder: str = Field("", max_length=MAX_NAME)
        muted_ids: list[str] = Field(default_factory=list)
        vox_ids: list[str] = Field(default_factory=list)
        canon_checks: bool = True
        narrator_style: dict[str, Any] = Field(default_factory=dict)
        status_line: str = Field("", max_length=200)
        dispositions: dict[str, Any] = Field(default_factory=dict)
        background: str | None = None
        objectives: list[dict[str, Any]] = Field(default_factory=list)
        content_rating: str | None = None
        seat: str | None = None
        lines: list[str] = Field(default_factory=list)
        veils: list[str] = Field(default_factory=list)
        table_notes: list[dict[str, Any]] = Field(default_factory=list)
        paused: bool = False
        campaign_id: str | None = None
        scenario_id: str | None = None
        variables: dict[str, str] = Field(default_factory=dict)
        group_settings: dict[str, Any] = Field(default_factory=dict)
        injections: list[dict[str, Any]] = Field(default_factory=list)

    class Update(ChatChecks, BaseModel):
        title: str | None = Field(None, min_length=1, max_length=MAX_TITLE)
        mode: str | None = None
        character_ids: list[str] | None = None
        persona_id: str | None = None
        preset_id: str | None = None
        endpoint_id: str | None = None
        author_note: str | None = Field(None, max_length=MAX_NOTE)
        lorebook_ids: list[str] | None = None
        lore_settings: dict[str, Any] | None = None
        system_prompt: str | None = Field(None, max_length=LIMITS["chat_system_prompt_characters"])
        summary: str | None = Field(None, max_length=LIMITS["chat_summary_characters"])
        tags: list[str] | None = None
        folder: str | None = Field(None, max_length=MAX_NAME)
        muted_ids: list[str] | None = None
        vox_ids: list[str] | None = None
        canon_checks: bool | None = None
        narrator_style: dict[str, Any] | None = None
        status_line: str | None = Field(None, max_length=200)
        dispositions: dict[str, Any] | None = None
        background: str | None = None
        objectives: list[dict[str, Any]] | None = None
        content_rating: str | None = None
        seat: str | None = None
        lines: list[str] | None = None
        veils: list[str] | None = None
        table_notes: list[dict[str, Any]] | None = None
        paused: bool | None = None
        campaign_id: str | None = None
        scenario_id: str | None = None
        variables: dict[str, str] | None = None
        group_settings: dict[str, Any] | None = None
        injections: list[dict[str, Any]] | None = None

    class Search(ApplicationModel.Search):
        title: StringSearchModel | None = None


def background_place(entities: Sequence[Mapping[str, Any]], history: Sequence[Mapping[str, Any]], scenario: str) -> str:
    """A background's place: the wiki location the story names last (SceneLocation over the campaign's
    locations), else the chat's own scenario (lib/generate.ts backgroundPlace)."""
    locations = [
        {**entity, "aliases": list(entity.get("aliases") or [])}
        for entity in entities
        if entity.get("kind") == "location" and not entity.get("deleted")
    ]
    story = set(PROMPT["story_channels"])
    lines = [
        {"text": str(turn["content"]), "channel": "story" if turn["channel"] in story else str(turn["channel"])}
        for turn in history
    ]
    at = scene_location(lines, locations)
    location = next((entity for entity in locations if entity["id"] == at), None)
    return str((location or {}).get("summary") or "").strip() or scenario.strip()


#: A stream's first answer from the model, waited for before the response opens (errors keep their status).
FIRST_ANSWER_SECONDS = 5.0
#: A model stream that goes quiet without closing is ended with what came (Zephyrex RPG, 2026-11-22: a
#: stream sat half a sentence in for minutes, holding the connection and the GPU slot).
STALL_FIRST_SECONDS = 180.0
STALL_AFTER_SECONDS = 60.0
#: How often a waiting stream says it's alive: an SSE comment, which the client's reader passes over.
HEARTBEAT_SECONDS = 10.0
HEARTBEAT = ": keepalive\n\n"


async def heartbeat_wait(task: Any, interval: float) -> AsyncIterator[Any]:
    """None every ``interval`` until ``task`` is done, then its result (its error raised)."""
    while True:
        done, _pending = await asyncio.wait({task}, timeout=interval)
        if done:
            yield task.result()
            return
        yield None


async def heartbeat_lines(upstream: Any, interval: float) -> AsyncIterator[str | None]:
    """The model's stream line by line, None for each ``interval`` that brings none (a heartbeat's turn)."""
    lines = upstream.aiter_lines().__aiter__()
    task: asyncio.Future[str] | None = None
    try:
        while True:
            task = asyncio.ensure_future(lines.__anext__())
            while True:
                done, _pending = await asyncio.wait({task}, timeout=interval)
                if done:
                    break
                yield None
            try:
                line = task.result()
            except StopAsyncIteration:
                return
            yield line
    finally:
        # A stream left early (a stall, the seat's turn): its pending read goes with it.
        if task is not None and not task.done():
            task.cancel()


async def heartbeat_iter(events: AsyncIterator[str], interval: float) -> AsyncIterator[str]:
    """A stream's pieces, with a heartbeat for each ``interval`` that brings none (a step's long pause)."""
    iterator = events.__aiter__()
    task: asyncio.Future[str] | None = None
    try:
        while True:
            task = asyncio.ensure_future(iterator.__anext__())
            while True:
                done, _pending = await asyncio.wait({task}, timeout=interval)
                if done:
                    break
                yield HEARTBEAT
            try:
                piece = task.result()
            except StopAsyncIteration:
                return
            yield piece
    finally:
        if task is not None and not task.done():
            task.cancel()


async def store_picture(model_registry: Any, requester_id: str, name: str, image: str) -> str | None:
    """A drawn picture (a data URL) kept as the requester's asset through the framework's attachments
    (as POST /v1/asset/upload keeps one); its id, or None where attachments aren't loaded."""
    import base64
    import hashlib
    import uuid

    try:
        from zephyrex.extensions.attachments.BLL_Attachments import AssetManager
        from zephyrex.extensions.cloud.EXT_Cloud import EXT_Cloud
    except ImportError:
        return None
    head, _comma, data = image.partition(",")
    content = base64.b64decode(data) if data else b""
    if not content:
        return None
    content_type = head.removeprefix("data:").split(";")[0] or "image/png"
    path = f"attachments/{requester_id}/{uuid.uuid4().hex}"
    stored = await EXT_Cloud.upload_file(path=path, content=content)
    asset = AssetManager(requester_id=requester_id, model_registry=model_registry).create(
        name=f"{name}.png",
        content_type=content_type,
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        provider=str(stored["provider"]),
        path=str(stored.get("path", path)),
    )
    return str(asset.id)


def decide_model(row: Any, purpose: str) -> str:
    """The model a decision of ``purpose`` asks: the decide endpoint's own map (its traits' purpose_models, by purpose)
    or its model. The operator, 2026-12-04, via Self Hosted AI: families switch to strands-e2b one at a time behind a
    setting, and back by flipping the same entry; antec's shim routes on the request's model name."""
    traits = getattr(row, "traits", None)
    mapped = traits.get("purpose_models") if isinstance(traits, Mapping) else None
    chosen = mapped.get(purpose) if isinstance(mapped, Mapping) else None
    return str(chosen) if isinstance(chosen, str) and chosen.strip() else str(row.model)


def certainty_level(purpose: str, model: str | None = None) -> float | None:
    """The level a decision of ``purpose`` must reach (contract decide_certainty): one number, or per model
    ({"d1-2b": 0.55, "strands-e2b": 0.29, "default": 0.55}), the default when the model has none."""
    level = CONTRACT["decide_certainty"].get(purpose)
    if isinstance(level, Mapping):
        level = level.get(str(model)) if model is not None and str(model) in level else level.get("default")
    return float(level) if isinstance(level, (int, float)) else None


def certain(answer: Mapping[str, Any] | None, purpose: str) -> bool:
    """Whether a decision is sure enough to act on (contract decide_certainty): its probability at or above the level
    for its purpose, for the model that answered it; a purpose with no level, or an answer with no probability, is
    taken as it is."""
    level = certainty_level(purpose, (answer or {}).get("model"))
    probability = (answer or {}).get("probability")
    return level is None or not isinstance(probability, (int, float)) or float(probability) >= float(level)


#: Each speaking model's voices, read from it once an hour (contract speech.$cast).
_VOICES: dict[str, tuple[float, list[dict[str, str]]]] = {}


async def _model_voices(endpoint: Any, key: str) -> list[dict[str, str]]:
    """The voices a speaking model lists (GET voices_path, else its model entry's), cached an hour; [] when it lists
    none, so the model's own default stands."""
    cached = _VOICES.get(str(endpoint.id))
    if cached is not None and time.monotonic() - cached[0] < 3600:
        return cached[1]
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    found: list[dict[str, str]] = []
    base = re.sub(r"/(chat/)?completions$", "", str(endpoint.base_url).rstrip("/"))
    try:
        async with httpx.AsyncClient(timeout=PING_TIMEOUT_SECONDS) as client:
            for url in (voices_url(endpoint.base_url), f"{base}/models/{endpoint.model}"):
                answer = await client.get(url, headers=headers)
                if answer.status_code < 400:
                    found = read_voices(answer.json())
                    if found:
                        break
    except (httpx.HTTPError, ValueError):
        found = []
    _VOICES[str(endpoint.id)] = (time.monotonic(), found)
    return found


#: The modes asked as structured turns (Structured.py): the narrator's, and a character's own turn.
STRUCTURED_MODES = ("narrate", "reply")


def structured_request(body: Mapping[str, Any], context: Mapping[str, Any]) -> dict[str, Any]:
    """A chat request asked for JSON items: the schema as response_format, its instruction just before the
    person's last line (SystemOrder.py), and no stop strings (the schema ends the turn)."""
    persona = context.get("persona")
    seat = str(persona["name"]) if persona is not None and context.get("playing_id") is not None else ""
    # A voice's turn is that character's items alone; the narrator's credits everyone.
    speaker = next((one["name"] for one in context.get("cast") or [] if one["id"] == context.get("speaker_id")), None)
    template = STRUCTURED["voice_instruction"] if speaker is not None else STRUCTURED["instruction"]
    content = (
        str(template)
        .replace("{{seat_name}}", seat or "the player")
        .replace("{{char}}", str(speaker or ""))
        .replace("{{manners}}", manners_listed(prompt_manners(context.get("system"))))
    )
    instruction = {"role": "system", "content": content}
    messages = list(body.get("messages") or [])
    last = max((index for index, message in enumerate(messages) if message.get("role") == "user"), default=-1)
    messages = [*messages, instruction] if last == -1 else [*messages[:last], instruction, *messages[last:]]
    asked = {key: value for key, value in body.items() if key != "stop"}
    return {
        **asked,
        "messages": messages,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": STRUCTURED["schema_name"], "schema": turn_schema(), "strict": True},
        },
    }


def hooks_campaign(frame: Any, campaign_id: str | None) -> str | None:
    """The wiki campaign whose hooks a chat's GM is told: a frame's wiki campaign, else the chat's campaign itself (a
    vault scenario is framed in the wiki campaign; scen202: a scenario start always has a frame, and the hooks were
    read only without one)."""
    return (getattr(frame, "wiki_campaign_id", None) or campaign_id) if frame is not None else campaign_id


def wiki_campaign_for(frames: Any, campaign_id: str | None) -> str | None:
    """A chat's wiki campaign: its campaign_id, or, while campaign frames remain, the wiki campaign of
    the frame it names (WorldLore.wiki_campaign_of). Remove with the frames."""
    if campaign_id is None:
        return None
    # A list, never a by-id get: a miss there is a logged 404 ("Request searched CampaignFrameModel", the build89
    # suite's syslog), and nearly every chat is a wiki campaign's, with no frame.
    found = frames.list(id=campaign_id, limit=1)
    if not found:
        return campaign_id
    frame = found[0]
    wiki: str | None = wiki_campaign_of(campaign_id, {campaign_id: getattr(frame, "wiki_campaign_id", None)})
    return wiki


class ChatManager(AbstractBLLManager[ChatModel], RouterMixin):
    _model = ChatModel

    def _sibling(self, manager: type[Any]) -> Any:
        return manager(requester_id=str(self.requester.id), model_registry=self.model_registry)

    def _owned(self, manager: type[Any], id: str, field: str) -> Any:
        """The record if the requester may use it; the framework's 422 otherwise."""
        try:
            return self._sibling(manager).get(id=id)
        except HTTPException as error:
            raise not_yours(field) from error

    def _check_references(self, fields: dict[str, Any], current_campaign: str | None = None) -> None:
        # A chat's characters are wiki persons (the composed suite), ones the requester can see.
        campaign = fields.get("campaign_id") or current_campaign
        for field in ("character_ids", "muted_ids", "vox_ids"):
            if fields.get(field):
                self._check_persons(list(fields[field]), field, campaign)
        for book_id in fields.get("lorebook_ids") or []:
            self._owned(LorebookManager, book_id, "lorebook_ids")
        for field, manager in (
            ("persona_id", PersonaManager),
            ("preset_id", GenerationPresetManager),
            ("endpoint_id", ModelEndpointManager),
            ("scenario_id", ScenarioManager),
        ):
            if fields.get(field) is not None:
                self._owned(manager, fields[field], field)
        if fields.get("campaign_id") is not None:
            self._check_campaign(fields["campaign_id"])

    def _check_persons(self, ids: list[str], field: str, campaign_id: str | None) -> None:
        """Every id is a wiki person the requester can see: in the chat's campaign, or read by id
        through the wiki (world_entities_by_id, when the wiki has it); the framework's 422 otherwise."""
        wiki = wiki_campaign_for(self._sibling(CampaignFrameManager), campaign_id)
        seen = {
            str(entity["id"])
            for entity in persons_for(self.model_registry, str(self.requester.id), wiki, ids)
            if entity.get("kind") == "person" and not entity.get("deleted")
        }
        if any(id_ not in seen for id_ in ids):
            raise not_yours(field)

    def _check_campaign(self, campaign_id: str) -> None:
        """A chat's campaign is a wiki campaign the requester can see (the composed suite), asked of the
        wiki's own world_entities ability; or, while frames remain, one of their campaign frames."""
        if self._sibling(CampaignFrameManager).list(id=campaign_id, limit=1):
            return
        read = loaded_ability(self.model_registry, "rpg_core", "world_entities")
        if read is None:
            raise not_yours("campaign_id")
        try:
            page = read(self.model_registry, str(self.requester.id), campaign_id, limit=1)
        except HTTPException as error:
            raise not_yours("campaign_id") from error
        if inspect.isawaitable(page):
            close = getattr(page, "close", None)
            if callable(close):
                close()

    def create(self, **kwargs: Any) -> Any:
        kwargs.setdefault("mode", "character")
        kwargs.setdefault("author_note", "")
        kwargs.setdefault("lorebook_ids", [])
        kwargs.setdefault("lore_settings", {})
        kwargs.setdefault("system_prompt", "")
        kwargs.setdefault("summary", "")
        kwargs.setdefault("tags", [])
        kwargs.setdefault("folder", "")
        kwargs.setdefault("muted_ids", [])
        kwargs.setdefault("vox_ids", [])
        kwargs.setdefault("canon_checks", True)
        kwargs.setdefault("narrator_style", {})
        kwargs.setdefault("status_line", "")
        kwargs.setdefault("dispositions", {})
        kwargs.setdefault("objectives", [])
        kwargs.setdefault("variables", {})
        kwargs.setdefault("group_settings", {})
        kwargs.setdefault("injections", [])
        kwargs.setdefault("lines", [])
        kwargs.setdefault("veils", [])
        kwargs.setdefault("table_notes", [])
        kwargs.setdefault("paused", False)
        self._check_references(kwargs)
        return super().create(**kwargs)

    def update(self, id: str, **kwargs: Any) -> Any:
        self._check_references(kwargs, getattr(self.get(id=id), "campaign_id", None))
        return super().update(id, **kwargs)

    def delete(self, id: str) -> None:
        # A chat's messages go with it.
        messages = ChatMessageManager(requester_id=str(self.requester.id), model_registry=self.model_registry)
        for message in messages.list(chat_id=id):
            ChatMessageManager.delete_one(messages, message.id)
        timers = ChatLoreStateManager(requester_id=str(self.requester.id), model_registry=self.model_registry)
        for state in timers.list(chat_id=id):
            timers.delete(state.id)
        # And its memories (A19).
        forget_chat(MemoryManager(requester_id=str(self.requester.id), model_registry=self.model_registry), id)
        super().delete(id)


# ---- chat_message ----------------------------------------------------------------------


def _revision(value: Any) -> Any:
    """A rewritten line's revision (contract revision): {original, reason, kind}, or None."""
    if value is None:
        return None
    if (
        not isinstance(value, dict)
        or set(value) != {"original", "reason", "kind"}
        or not isinstance(value["original"], str)
        or len(value["original"]) > LIMITS["message_characters"]
        or not isinstance(value["reason"], str)
        or len(value["reason"]) > LIMITS["revision_reason_characters"]
        or value["kind"] not in CONTRACT["revision"]["kinds"]
    ):
        raise ValueError("A revision is {original, reason, kind}, kind canon, voice or meta")
    return value


class MessageChecks(PlainModel):
    @field_validator("role", check_fields=False)
    @classmethod
    def _checked_role(cls, value: Any) -> Any:
        return _one_of(value, MESSAGE_ROLES, "role")

    @field_validator("channel", check_fields=False)
    @classmethod
    def _checked_channel(cls, value: Any) -> Any:
        return _one_of(value, MESSAGE_CHANNELS, "channel")

    @field_validator("swipes", check_fields=False)
    @classmethod
    def _checked_swipes(cls, value: Any) -> Any:
        return _swipes(value)

    @field_validator("revision", check_fields=False)
    @classmethod
    def _checked_revision(cls, value: Any) -> Any:
        return _revision(value)


class ChatMessageModel(ApplicationModel, UpdateMixinModel, metaclass=ModelMeta):
    Manager: ClassVar[type["ChatMessageManager"]]
    chat_id: str = Field(..., description="The chat")
    parent_id: str | None = Field(None, description="The message it answers (null: the chat's start)")
    role: str = Field(..., description="user, character, narrator or system")
    channel: str = Field("ic", description="ic, ooc, gm, roll or system")
    speaker_character_id: str | None = Field(None, description="The character who speaks it")
    swipes: list[str] = Field(default_factory=list, description="Its alternatives")
    swipe_index: int = Field(0, description="The alternative shown")
    bookmarked: bool = Field(False, description="Bookmarked")
    images: list[str] = Field(default_factory=list, description="Pictures sent with it (data URLs)")
    x_carded: bool = Field(False, description="X-carded by the table: kept, never read by the model")
    hidden: bool = Field(False, description="Hidden by the person (/hide): kept on screen, never read by the model")
    generated: bool = Field(
        False, description="Written by a model, never typed by the person: never the GM seat's own line"
    )
    revision: dict[str, Any] | None = Field(
        None, description="A line written again: the first answer, why it was rewritten, and how (canon, voice, meta)"
    )
    line_labels: list[dict[str, Any]] | None = Field(
        None, description="Each line labelled by the decision model: kind, actor, target, manner, icon (label_lines)"
    )
    flags: list[dict[str, Any]] | None = Field(
        None, description="What the checks found in a model's line, kept as written: [{kind, note, spans}]"
    )

    table_comment: ClassVar[str] = "Zephyrex RPG AI chat messages"

    class Create(MessageChecks, BaseModel):
        chat_id: str = Field(..., min_length=1)
        parent_id: str | None = None
        role: str = Field(...)
        channel: str = "ic"
        speaker_character_id: str | None = None
        swipes: list[str] = Field(...)
        swipe_index: int = Field(0, ge=0)
        bookmarked: bool = False
        images: list[str] = Field(default_factory=list)
        revision: dict[str, Any] | None = None
        generated: bool = False
        flags: list[dict[str, Any]] | None = None

        @field_validator("flags")
        @classmethod
        def _checked_flags(cls, value: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
            checked: list[dict[str, Any]] | None = checked_flags(value)
            return checked

        @field_validator("images")
        @classmethod
        def _checked_images(cls, value: list[str]) -> list[str]:
            if len(value) > LIMITS["images_per_message"]:
                raise ValueError(f"At most {LIMITS['images_per_message']} pictures")
            for image in value:
                _avatar(image)
            return value

        @model_validator(mode="after")
        def _shown_swipe_exists(self) -> "ChatMessageModel.Create":
            if self.swipe_index >= len(self.swipes):
                raise ValueError("swipe_index must name one of the swipes")
            return self

    # A message stays in its chat and keeps its place in the tree; what it says, and which
    # alternative shows, can change.
    class Update(MessageChecks, BaseModel):
        channel: str | None = None
        swipes: list[str] | None = None
        swipe_index: int | None = Field(None, ge=0)
        bookmarked: bool | None = None
        x_carded: bool | None = None
        hidden: bool | None = None
        # A flag dismissed by the person (StoryFlag): the rest, or null.
        flags: list[dict[str, Any]] | None = None

        @field_validator("flags")
        @classmethod
        def _checked_flags(cls, value: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
            checked: list[dict[str, Any]] | None = checked_flags(value)
            return checked

    class Search(ApplicationModel.Search):
        chat_id: StringSearchModel | None = None


class ChatMessageManager(AbstractBLLManager[ChatMessageModel], RouterMixin):
    _model = ChatMessageModel

    def _invalid(self, field: str, message: str) -> HTTPException:
        return HTTPException(
            status_code=422,
            detail={
                "message": "Validation error",
                "code": "validation_error",
                "errors": [{"loc": [field], "msg": message}],
            },
        )

    def _story_flags(self, role: str | None, channel: str | None, swipes: Any, flags: Any) -> Any:
        """The store's rule for the story (the operator, 2026-12-13: these mistakes must be impossible, not caught path
        by path), kept as written (the operator, 2026-12-13: nothing a model writes is rewritten on its own): a
        character's or narrator's story line that holds the table's words (a roll, its outcomes, a hold) is flagged,
        and the story model never reads them (Prompt.py's _story_only). The roll channel itself is the table's."""
        if role not in ("character", "narrator") or channel not in PROMPT["story_channels"] or channel == "roll":
            return flags
        if not isinstance(swipes, list) or not swipes:
            return flags
        shown = str(swipes[0])
        return with_flag(flags, "table_line", table_lines(shown))

    def create(self, **kwargs: Any) -> Any:
        kwargs.setdefault("channel", "ic")
        kwargs["flags"] = self._story_flags(
            kwargs.get("role"), kwargs["channel"], kwargs.get("swipes"), kwargs.get("flags")
        )
        kwargs.setdefault("swipe_index", 0)
        kwargs.setdefault("bookmarked", False)
        kwargs.setdefault("images", [])
        kwargs.setdefault("x_carded", False)
        kwargs.setdefault("hidden", False)
        kwargs.setdefault("generated", False)
        chats = ChatManager(requester_id=str(self.requester.id), model_registry=self.model_registry)
        try:
            chat = chats.get(id=kwargs["chat_id"])
        except HTTPException as error:
            raise not_yours("chat_id") from error
        parent = kwargs.get("parent_id")
        if parent is not None and not any(message.id == parent for message in super().list(chat_id=chat.id)):
            raise self._invalid("parent_id", "The parent must be a message in the same chat")
        speaker = kwargs.get("speaker_character_id")
        if speaker is not None and speaker not in (chat.character_ids or []):
            raise self._invalid("speaker_character_id", "The speaker must be a character in the chat")
        created = super().create(**kwargs)
        # A new turn brings its chat to the top of the list.
        chats.update(chat.id, title=chat.title)
        return created

    def update(self, id: str, **kwargs: Any) -> Any:
        current = self.get(id=id)
        swipes: list[str] = kwargs["swipes"] if kwargs.get("swipes") is not None else (current.swipes or [])
        index: int = kwargs["swipe_index"] if kwargs.get("swipe_index") is not None else (current.swipe_index or 0)
        if index >= len(swipes):
            raise self._invalid("swipe_index", "swipe_index must name one of the swipes")
        return super().update(id, **kwargs)

    def delete_one(self, id: str) -> None:
        super().delete(id)

    def delete(self, id: str) -> None:
        # A message's replies have nothing to answer once it is gone: its whole branch goes with it.
        message = self.get(id=id)
        in_chat = super().list(chat_id=message.chat_id)
        doomed = {id}
        grew = True
        while grew:
            before = len(doomed)
            doomed |= {other.id for other in in_chat if other.parent_id in doomed}
            grew = len(doomed) > before
        for doomed_id in doomed:
            super().delete(doomed_id)

    def list(self, *args: Any, **kwargs: Any) -> Any:
        # Oldest first: a chat reads in the order it was written (as the lite edition answers).
        rows = super().list(*args, **kwargs)
        return sorted(rows, key=lambda row: str(getattr(row, "created_at", ""))) if isinstance(rows, list) else rows


# ---- generation_preset -----------------------------------------------------------------


class PresetChecks(PlainModel):
    @field_validator(
        "temperature", "top_p", "top_k", "repetition_penalty", "max_tokens", "context_tokens", check_fields=False
    )
    @classmethod
    def _within_range(cls, value: Any, info: Any) -> Any:
        return _ranged(info.field_name, value)

    @field_validator("stop", check_fields=False)
    @classmethod
    def _checked_stops(cls, value: Any) -> Any:
        return _stops(value)

    @field_validator("prompt_layout", check_fields=False)
    @classmethod
    def _checked_layout(cls, value: Any) -> Any:
        return _prompt_layout(value)

    @field_validator("logit_bias", check_fields=False)
    @classmethod
    def _checked_bias(cls, value: Any) -> Any:
        extras = CONTRACT["sampler_extras"]
        low, high = extras["logit_bias_range"]
        if value is not None and (
            len(value) > extras["logit_bias_entries"]
            or any(
                not key.isdigit() or isinstance(bias, bool) or not low <= bias <= high for key, bias in value.items()
            )
        ):
            raise ValueError(
                f"At most {extras['logit_bias_entries']} token ids (whole numbers), each biased {low} to {high}"
            )
        return value

    @field_validator("guidance_scale", check_fields=False)
    @classmethod
    def _checked_guidance(cls, value: Any) -> Any:
        low, high = CONTRACT["sampler_extras"]["guidance_scale_range"]
        if value is not None and not low <= value <= high:
            raise ValueError(f"guidance_scale is {low} to {high}")
        return value

    @field_validator("samplers", check_fields=False)
    @classmethod
    def _checked_samplers(cls, value: Any) -> Any:
        problem = None if value is None else sampler_problem(value)
        if problem is not None:
            raise ValueError(problem)
        return value


class GenerationPresetModel(ApplicationModel, UpdateMixinModel, metaclass=ModelMeta):
    Manager: ClassVar[type["GenerationPresetManager"]]
    name: str = Field(..., description="Name")
    temperature: float = Field(PRESET_DEFAULTS["temperature"])
    top_p: float = Field(PRESET_DEFAULTS["top_p"])
    top_k: int = Field(int(PRESET_DEFAULTS["top_k"]))
    repetition_penalty: float = Field(PRESET_DEFAULTS["repetition_penalty"])
    max_tokens: int = Field(int(PRESET_DEFAULTS["max_tokens"]))
    context_tokens: int = Field(int(PRESET_DEFAULTS["context_tokens"]))
    stop: list[str] = Field(default_factory=list)
    prompt_layout: list[dict[str, Any]] = Field(
        default_factory=list, description="The prompt manager's sections, in order"
    )
    logit_bias: dict[str, float] = Field(
        default_factory=dict, description="Token id to bias, for chat APIs that take it"
    )
    negative_prompt: str = Field("", description="What classifier-free guidance steers away from")
    guidance_scale: float | None = Field(None, description="How hard guidance steers (null: none)")
    samplers: dict[str, Any] = Field(
        default_factory=dict, description="SillyTavern's further samplers (audit gap 2): only the ones set"
    )

    table_comment: ClassVar[str] = "Zephyrex RPG AI sampler presets"

    class Create(PresetChecks, BaseModel):
        name: str = Field(..., min_length=1, max_length=MAX_NAME)
        temperature: float = PRESET_DEFAULTS["temperature"]
        top_p: float = PRESET_DEFAULTS["top_p"]
        top_k: int = int(PRESET_DEFAULTS["top_k"])
        repetition_penalty: float = PRESET_DEFAULTS["repetition_penalty"]
        max_tokens: int = int(PRESET_DEFAULTS["max_tokens"])
        context_tokens: int = int(PRESET_DEFAULTS["context_tokens"])
        stop: list[str] = Field(default_factory=list)
        prompt_layout: list[dict[str, Any]] = Field(default_factory=list)
        logit_bias: dict[str, float] = Field(default_factory=dict)
        negative_prompt: str = Field("", max_length=LIMITS["card_field_characters"])
        guidance_scale: float | None = None
        samplers: dict[str, Any] = Field(default_factory=dict)

    class Update(PresetChecks, BaseModel):
        name: str | None = Field(None, min_length=1, max_length=MAX_NAME)
        temperature: float | None = None
        top_p: float | None = None
        top_k: int | None = None
        repetition_penalty: float | None = None
        max_tokens: int | None = None
        context_tokens: int | None = None
        stop: list[str] | None = None
        prompt_layout: list[dict[str, Any]] | None = None
        logit_bias: dict[str, float] | None = None
        negative_prompt: str | None = Field(None, max_length=LIMITS["card_field_characters"])
        guidance_scale: float | None = None
        samplers: dict[str, Any] | None = None

    class Search(ApplicationModel.Search):
        name: StringSearchModel | None = None


class GenerationPresetManager(AbstractBLLManager[GenerationPresetModel], RouterMixin):
    _model = GenerationPresetModel

    def create(self, **kwargs: Any) -> Any:
        # Scalar defaults are written; the list's must be explicit.
        kwargs.setdefault("stop", [])
        kwargs.setdefault("prompt_layout", [])
        kwargs.setdefault("logit_bias", {})
        kwargs.setdefault("negative_prompt", "")
        kwargs.setdefault("samplers", {})
        for setting, value in PRESET_DEFAULTS.items():
            kwargs.setdefault(setting, value)
        return super().create(**kwargs)


# ---- model_endpoint --------------------------------------------------------------------


class EndpointChecks(PlainModel):
    @field_validator("base_url", check_fields=False)
    @classmethod
    def _checked_url(cls, value: Any) -> Any:
        return _base_url(value)

    @field_validator("api", check_fields=False)
    @classmethod
    def _checked_api(cls, value: Any) -> Any:
        return _one_of(value, [*CONTRACT["endpoint_apis"], *CONTRACT["search_apis"]], "api")

    @model_validator(mode="after")
    def _search_serves_search_alone(self) -> Any:
        """A search source (A42) serves search alone, and only a search source serves search."""
        api, roles = getattr(self, "api", None), getattr(self, "roles", None)
        if api is None or roles is None:
            return self
        if api in CONTRACT["search_apis"] and list(roles) != ["search"]:
            raise ValueError("A search source serves only the search role")
        if api not in CONTRACT["search_apis"] and "search" in roles:
            raise ValueError("Only a search source (searxng, brave) serves the search role")
        return self

    @field_validator("traits", check_fields=False)
    @classmethod
    def _checked_traits(cls, value: Any) -> Any:
        """Its reputation (NarratorStyle.py), over the seeds in contract/model-traits.json."""
        problem = None if value is None else traits_problem(value)
        if problem is not None:
            raise ValueError(problem)
        return value

    @field_validator("extra_headers", check_fields=False)
    @classmethod
    def _checked_extra_headers(cls, value: Any) -> Any:
        problem = None if value is None else extra_headers_problem(value)
        if problem is not None:
            raise ValueError(problem)
        return value

    @field_validator("extra_body", check_fields=False)
    @classmethod
    def _checked_extra_body(cls, value: Any) -> Any:
        problem = None if value is None else extra_body_problem(value)
        if problem is not None:
            raise ValueError(problem)
        return value

    @field_validator("roles", check_fields=False)
    @classmethod
    def _checked_roles(cls, value: Any) -> Any:
        if value is not None and (
            len(set(value)) != len(value) or any(role not in CONTRACT["endpoint_roles"] for role in value)
        ):
            raise ValueError(f"roles are {', '.join(CONTRACT['endpoint_roles'])}, each once")
        return value

    @field_validator("image_size", check_fields=False)
    @classmethod
    def _checked_image_size(cls, value: Any) -> Any:
        if value in (None, ""):
            return value
        return _one_of(value, CONTRACT["picture"]["sizes"], "image_size")

    @field_validator("instruct_template", check_fields=False)
    @classmethod
    def _checked_template(cls, value: Any) -> Any:
        return _one_of(value, list(CONTRACT["instruct_templates"]), "instruct_template")


# ---- instruct_template (A17) -------------------------------------------------------------

CUSTOM = CONTRACT["instruct_custom"]


class InstructTemplateChecks(PlainModel):
    @field_validator("stop", check_fields=False)
    @classmethod
    def _checked_stop(cls, value: Any) -> Any:
        if value is not None and (
            len(value) > CUSTOM["stops"] or any(not item or len(item) > CUSTOM["stop_characters"] for item in value)
        ):
            raise ValueError(
                f"At most {CUSTOM['stops']} stop strings, each 1 to {CUSTOM['stop_characters']} characters"
            )
        return value


class InstructTemplateModel(ApplicationModel, UpdateMixinModel, metaclass=ModelMeta):
    """A person's own instruct template (A17): the markup a text API's model was trained on."""

    Manager: ClassVar[type["InstructTemplateManager"]]
    name: str = Field(..., description="Name")
    start: str = Field("", description="Before everything")
    system_prefix: str = Field("", description="Before a system message")
    system_suffix: str = Field("", description="After a system message")
    user_prefix: str = Field("", description="Before a user message")
    user_suffix: str = Field("", description="After a user message")
    assistant_prefix: str = Field("", description="Before a reply")
    assistant_suffix: str = Field("", description="After a reply")
    stop: list[str] = Field(default_factory=list, description="Where the model's reply ends")
    include_names: bool = Field(False, description="Every turn named (SillyTavern's Include Names)")
    activation_regex: str = Field("", description="Used for an endpoint whose model's name this matches")
    story_string: str = Field("", description="SillyTavern's context template: the story in place of the card")
    example_separator: str = Field("", description="Before the example dialogue")
    chat_start: str = Field("", description="After the story, before the chat")

    table_comment: ClassVar[str] = "Zephyrex RPG AI instruct templates"

    class Create(InstructTemplateChecks, BaseModel):
        name: str = Field(..., min_length=1, max_length=MAX_NAME)
        start: str = Field("", max_length=CUSTOM["field_characters"])
        system_prefix: str = Field("", max_length=CUSTOM["field_characters"])
        system_suffix: str = Field("", max_length=CUSTOM["field_characters"])
        user_prefix: str = Field("", max_length=CUSTOM["field_characters"])
        user_suffix: str = Field("", max_length=CUSTOM["field_characters"])
        assistant_prefix: str = Field("", max_length=CUSTOM["field_characters"])
        assistant_suffix: str = Field("", max_length=CUSTOM["field_characters"])
        stop: list[str] = Field(default_factory=list)
        include_names: bool = False
        activation_regex: str = Field("", max_length=CUSTOM["activation_regex_characters"])
        story_string: str = Field("", max_length=CUSTOM["story_characters"])
        example_separator: str = Field("", max_length=CUSTOM["field_characters"])
        chat_start: str = Field("", max_length=CUSTOM["field_characters"])

    class Update(InstructTemplateChecks, BaseModel):
        name: str | None = Field(None, min_length=1, max_length=MAX_NAME)
        start: str | None = Field(None, max_length=CUSTOM["field_characters"])
        system_prefix: str | None = Field(None, max_length=CUSTOM["field_characters"])
        system_suffix: str | None = Field(None, max_length=CUSTOM["field_characters"])
        user_prefix: str | None = Field(None, max_length=CUSTOM["field_characters"])
        user_suffix: str | None = Field(None, max_length=CUSTOM["field_characters"])
        assistant_prefix: str | None = Field(None, max_length=CUSTOM["field_characters"])
        assistant_suffix: str | None = Field(None, max_length=CUSTOM["field_characters"])
        stop: list[str] | None = None
        include_names: bool | None = None
        activation_regex: str | None = Field(None, max_length=CUSTOM["activation_regex_characters"])
        story_string: str | None = Field(None, max_length=CUSTOM["story_characters"])
        example_separator: str | None = Field(None, max_length=CUSTOM["field_characters"])
        chat_start: str | None = Field(None, max_length=CUSTOM["field_characters"])

    class Search(ApplicationModel.Search):
        name: StringSearchModel | None = None


class InstructTemplateManager(AbstractBLLManager[InstructTemplateModel], RouterMixin):
    _model = InstructTemplateModel

    def create(self, **kwargs: Any) -> Any:
        kwargs.setdefault("stop", [])
        kwargs.setdefault("include_names", False)
        for field in ("activation_regex", "story_string", "example_separator", "chat_start"):
            kwargs.setdefault(field, "")
        return super().create(**kwargs)


def template_fields(row: Any) -> dict[str, Any]:
    """A stored template as the twins' render_instruct reads one, with SillyTavern's context template
    and Include Names (audit gap 4)."""
    context = {field: getattr(row, field, "") or "" for field in ("story_string", "example_separator", "chat_start")}
    return (
        {field: getattr(row, field) or "" for field in CUSTOM["fields"]}
        | {"stop": list(row.stop or []), "include_names": bool(getattr(row, "include_names", False))}
        | context
    )


class ModelEndpointModel(ApplicationModel, UpdateMixinModel, metaclass=ModelMeta):
    Manager: ClassVar[type["ModelEndpointManager"]]
    name: str = Field(..., description="Name")
    base_url: str = Field(..., description="The endpoint's OpenAI-compatible address")
    model: str = Field(..., description="The model to ask")
    is_default: bool = Field(False, description="Used by chats that name no model")
    api: str = Field("chat", description="chat (chat completions) or text (one prompt in the instruct template)")
    roles: list[str] = Field(default_factory=list, description="What it is used for: story, gm, summary, translate")
    instruct_template: str = Field("chatml", description="A text API's prompt markup")
    custom_template_id: str | None = Field(
        None, description="The person's own template (A17), used in place of instruct_template"
    )
    image_size: str = Field("", description="The size it is asked to draw at (A30); empty for the contract's default")
    extra_body: dict[str, Any] = Field(
        default_factory=dict, description="Extra request fields, merged into each request it's sent"
    )
    extra_headers: dict[str, str] = Field(
        default_factory=dict, description="Extra request headers, sent with each request to it"
    )
    traits: dict[str, Any] = Field(
        default_factory=dict, description="Its reputation as a narrator, over the contract's seeds for its model"
    )
    has_api_key: bool = Field(False, description="Set by the server: whether a key is stored")
    # Write-only: excluded from every serialization, kept encrypted.
    api_key: str | None = Field(None, exclude=True, description="Set by the server: the encrypted API key")

    table_comment: ClassVar[str] = "Zephyrex RPG AI model endpoints"

    class Create(EndpointChecks, BaseModel):
        name: str = Field(..., min_length=1, max_length=MAX_NAME)
        base_url: str = Field(..., min_length=1, max_length=MAX_URL)
        model: str = Field(..., min_length=1, max_length=MAX_MODEL)
        api_key: str = Field("", max_length=MAX_STORED_KEY)
        # Set by the manager from the key, never by a client (it drops one sent).
        has_api_key: bool = False
        is_default: bool = False
        api: str = "chat"
        instruct_template: str = "chatml"
        custom_template_id: str | None = None
        image_size: str = ""
        roles: list[str] = Field(default_factory=list)
        extra_body: dict[str, Any] = Field(default_factory=dict)
        extra_headers: dict[str, str] = Field(default_factory=dict)
        traits: dict[str, Any] = Field(default_factory=dict)

    class Update(EndpointChecks, BaseModel):
        name: str | None = Field(None, min_length=1, max_length=MAX_NAME)
        base_url: str | None = Field(None, min_length=1, max_length=MAX_URL)
        model: str | None = Field(None, min_length=1, max_length=MAX_MODEL)
        api_key: str | None = Field(None, max_length=MAX_STORED_KEY)
        has_api_key: bool | None = None
        is_default: bool | None = None
        api: str | None = None
        instruct_template: str | None = None
        custom_template_id: str | None = None
        image_size: str | None = None
        roles: list[str] | None = None
        extra_body: dict[str, Any] | None = None
        extra_headers: dict[str, str] | None = None
        traits: dict[str, Any] | None = None

    class Search(ApplicationModel.Search):
        name: StringSearchModel | None = None


def _keyed(fields: dict[str, Any]) -> dict[str, Any]:
    """The write with its API key encrypted (an empty key clears it) and ``has_api_key`` set from
    it; a ``has_api_key`` the client sent is dropped."""
    fields.pop("has_api_key", None)
    raw = fields.get("api_key")
    if isinstance(raw, str) and len(raw) > MAX_KEY:
        raise HTTPException(
            status_code=422,
            detail={"message": f"An API key is at most {MAX_KEY} characters", "code": "validation_error"},
        )
    if "api_key" not in fields or fields["api_key"] is None:
        fields.pop("api_key", None)
        return fields
    key = fields.pop("api_key")
    return {**fields, "api_key": encrypt_secret(key) if key else None, "has_api_key": bool(key)}


class ModelEndpointManager(AbstractBLLManager[ModelEndpointModel], RouterMixin):
    _model = ModelEndpointModel

    def _clear_other_defaults(self, keep_id: str | None) -> None:
        for other in super().list(is_default=True):
            if other.id != keep_id:
                super().update(other.id, is_default=False)

    def _check_custom_template(self, template_id: Any) -> None:
        """A custom template (A17) must be one of the requester's own."""
        if not template_id:
            return
        try:
            InstructTemplateManager(requester_id=str(self.requester.id), model_registry=self.model_registry).get(
                id=template_id
            )
        except HTTPException as error:
            raise HTTPException(
                status_code=422,
                detail={
                    "message": "Validation error",
                    "code": "validation_error",
                    "errors": [{"loc": ["custom_template_id"], "msg": "Not one of your instruct templates"}],
                },
            ) from error

    def create(self, **kwargs: Any) -> Any:
        kwargs.setdefault("is_default", False)
        # JSON columns get no column default: an unset list is stored as [] (as every manager here does).
        kwargs.setdefault("roles", [])
        kwargs.setdefault("extra_body", {})
        kwargs.setdefault("extra_headers", {})
        kwargs.setdefault("traits", {})
        self._check_custom_template(kwargs.get("custom_template_id"))
        if kwargs["is_default"]:
            self._clear_other_defaults(None)
        return super().create(**{"has_api_key": False, **_keyed(kwargs)})

    def update(self, id: str, **kwargs: Any) -> Any:
        self._check_custom_template(kwargs.get("custom_template_id"))
        updated = super().update(id, **_keyed(kwargs))
        if kwargs.get("is_default"):
            self._clear_other_defaults(id)
        return updated


# ---- regex_script ----------------------------------------------------------------------

REGEX = CONTRACT["regex"]


def _regex_find(value: Any) -> Any:
    if value is not None and compile_find(value) is None:
        raise ValueError("The pattern does not compile (flags: g, i, m, s)")
    return value


def _regex_placements(value: Any) -> Any:
    if value is not None and (
        not value or len(set(value)) != len(value) or any(one not in REGEX["placements"] for one in value)
    ):
        raise ValueError(f"placements are one or more of {', '.join(REGEX['placements'])}, each once")
    return value


def _regex_depth(value: Any) -> Any:
    low, high = REGEX["depth_range"]
    if value is not None and not low <= value <= high:
        raise ValueError(f"A depth is {low} to {high}")
    return value


class RegexChecks(PlainModel):
    @field_validator("find", check_fields=False)
    @classmethod
    def _checked_find(cls, value: Any) -> Any:
        return _regex_find(value)

    @field_validator("placements", check_fields=False)
    @classmethod
    def _checked_placements(cls, value: Any) -> Any:
        return _regex_placements(value)

    @field_validator("min_depth", "max_depth", check_fields=False)
    @classmethod
    def _checked_depth(cls, value: Any) -> Any:
        return _regex_depth(value)


class RegexScriptModel(ApplicationModel, UpdateMixinModel, metaclass=ModelMeta):
    Manager: ClassVar[type["RegexScriptManager"]]
    name: str = Field(..., description="Name")
    find: str = Field(..., description="/pattern/flags (g, i, m, s) or a bare pattern")
    replace: str = Field("", description="The replacement: $1, $&, {{match}}, $$")
    placements: list[str] = Field(default_factory=lambda: ["ai_output"], description="user_input and/or ai_output")
    display_only: bool = Field(False, description="Only as the message is shown")
    prompt_only: bool = Field(False, description="Only as the model reads it")
    min_depth: int | None = Field(None, description="Newest message is 0")
    max_depth: int | None = Field(None, description="Newest message is 0")
    enabled: bool = Field(True, description="Whether it runs")
    position: int = Field(0, description="Scripts run in this order")

    table_comment: ClassVar[str] = "Zephyrex RPG AI regex scripts"

    class Create(RegexChecks, BaseModel):
        name: str = Field(..., min_length=1, max_length=MAX_NAME)
        find: str = Field(..., min_length=1, max_length=LIMITS["regex_pattern_characters"])
        replace: str = Field("", max_length=LIMITS["regex_replacement_characters"])
        placements: list[str] = Field(default_factory=lambda: ["ai_output"])
        display_only: bool = False
        prompt_only: bool = False
        min_depth: int | None = None
        max_depth: int | None = None
        enabled: bool = True
        position: int = Field(0, ge=0, le=LIMITS["regex_scripts"])

        @model_validator(mode="after")
        def _one_target(self) -> "RegexScriptModel.Create":
            if self.display_only and self.prompt_only:
                raise ValueError("A script is display-only or prompt-only, not both")
            return self

    class Update(RegexChecks, BaseModel):
        name: str | None = Field(None, min_length=1, max_length=MAX_NAME)
        find: str | None = Field(None, min_length=1, max_length=LIMITS["regex_pattern_characters"])
        replace: str | None = Field(None, max_length=LIMITS["regex_replacement_characters"])
        placements: list[str] | None = None
        display_only: bool | None = None
        prompt_only: bool | None = None
        min_depth: int | None = None
        max_depth: int | None = None
        enabled: bool | None = None
        position: int | None = Field(None, ge=0, le=LIMITS["regex_scripts"])

    class Search(ApplicationModel.Search):
        name: StringSearchModel | None = None


class RegexScriptManager(AbstractBLLManager[RegexScriptModel], RouterMixin):
    _model = RegexScriptModel

    def create(self, **kwargs: Any) -> Any:
        for key, value in (
            ("replace", ""),
            ("placements", ["ai_output"]),
            ("display_only", False),
            ("prompt_only", False),
            ("enabled", True),
            ("position", 0),
        ):
            kwargs.setdefault(key, value)
        return super().create(**kwargs)

    def list(self, *args: Any, **kwargs: Any) -> Any:
        # In the order they run (as the lite edition answers).
        rows = super().list(*args, **kwargs)
        return sorted(rows, key=lambda row: (row.position, row.name)) if isinstance(rows, list) else rows


# ---- quick_reply -----------------------------------------------------------------------

QUICK = CONTRACT["quick_reply"]


class QuickReplyChecks(PlainModel):
    @field_validator("action", check_fields=False)
    @classmethod
    def _checked_action(cls, value: Any) -> Any:
        return _one_of(value, QUICK["actions"], "action")

    @field_validator("channel", check_fields=False)
    @classmethod
    def _checked_channel(cls, value: Any) -> Any:
        return _one_of(value, QUICK["channels"], "channel")

    @field_validator("auto_run", check_fields=False)
    @classmethod
    def _checked_auto_run(cls, value: Any) -> Any:
        return _one_of(value, QUICK["auto_runs"], "auto_run")


def quick_reply_loops(action: str, auto_run: str) -> bool:
    """Whether a quick reply would run without end (A38): one that sends, run after a send or a reply."""
    return action == "send" and auto_run not in QUICK["sending_auto_runs"]


QUICK_LOOP_MESSAGE = "A quick reply that runs after a send or a reply can only fill the composer"


class QuickReplyModel(ApplicationModel, UpdateMixinModel, metaclass=ModelMeta):
    Manager: ClassVar[type["QuickReplyManager"]]
    label: str = Field(..., description="The button's label")
    message: str = Field(..., description="The line it sends or fills in ({{char}} and {{user}} filled)")
    action: str = Field("send", description="send, or fill in the composer")
    channel: str = Field("ic", description="ic (the story) or ooc (table talk)")
    enabled: bool = Field(True, description="Whether it shows")
    position: int = Field(0, description="Buttons show in this order")
    auto_run: str = Field("none", description="When it runs by itself: none, chat_open, after_send or after_reply")

    table_comment: ClassVar[str] = "Zephyrex RPG AI quick replies"

    class Create(QuickReplyChecks, BaseModel):
        label: str = Field(..., min_length=1, max_length=LIMITS["quick_reply_label_characters"])
        message: str = Field(..., min_length=1, max_length=LIMITS["message_characters"])
        action: str = "send"
        channel: str = "ic"
        enabled: bool = True
        position: int = Field(0, ge=0, le=LIMITS["quick_replies"])
        auto_run: str = "none"

    class Update(QuickReplyChecks, BaseModel):
        label: str | None = Field(None, min_length=1, max_length=LIMITS["quick_reply_label_characters"])
        message: str | None = Field(None, min_length=1, max_length=LIMITS["message_characters"])
        action: str | None = None
        channel: str | None = None
        enabled: bool | None = None
        position: int | None = Field(None, ge=0, le=LIMITS["quick_replies"])
        auto_run: str | None = None

    class Search(ApplicationModel.Search):
        label: StringSearchModel | None = None


class QuickReplyManager(AbstractBLLManager[QuickReplyModel], RouterMixin):
    _model = QuickReplyModel

    def _invalid(self, field: str, message: str) -> HTTPException:
        return HTTPException(
            status_code=422,
            detail={
                "message": "Validation error",
                "code": "validation_error",
                "errors": [{"loc": [field], "msg": message}],
            },
        )

    def create(self, **kwargs: Any) -> Any:
        for key, value in (
            ("action", "send"),
            ("channel", "ic"),
            ("enabled", True),
            ("position", 0),
            ("auto_run", "none"),
        ):
            kwargs.setdefault(key, value)
        if quick_reply_loops(kwargs["action"], kwargs["auto_run"]):
            raise self._invalid("auto_run", QUICK_LOOP_MESSAGE)
        return super().create(**kwargs)

    def update(self, id: str, **kwargs: Any) -> Any:
        current = self.get(id=id)
        action: str = kwargs["action"] if kwargs.get("action") is not None else (current.action or "")
        auto_run: str = kwargs["auto_run"] if kwargs.get("auto_run") is not None else (current.auto_run or "none")
        if quick_reply_loops(action, auto_run):
            raise self._invalid("auto_run", QUICK_LOOP_MESSAGE)
        return super().update(id, **kwargs)

    def list(self, *args: Any, **kwargs: Any) -> Any:
        rows = super().list(*args, **kwargs)
        return sorted(rows, key=lambda row: (row.position, row.label)) if isinstance(rows, list) else rows


# ---- data_document ---------------------------------------------------------------------

BANK = CONTRACT["data_bank"]


class DataDocumentChecks(PlainModel):
    @field_validator("scope", check_fields=False)
    @classmethod
    def _checked_scope(cls, value: Any) -> Any:
        return _one_of(value, BANK["scopes"], "scope")


class DataDocumentModel(ApplicationModel, UpdateMixinModel, metaclass=ModelMeta):
    Manager: ClassVar[type["DataDocumentManager"]]
    name: str = Field(..., description="Name")
    text: str = Field(..., description="The document's text")
    scope: str = Field("global", description="global, chat or character")
    scope_id: str | None = Field(None, description="The chat or character it is for (null when global)")

    table_comment: ClassVar[str] = "Zephyrex RPG AI data bank documents"

    class Create(DataDocumentChecks, BaseModel):
        name: str = Field(..., min_length=1, max_length=MAX_NAME)
        text: str = Field(..., min_length=1, max_length=LIMITS["data_document_characters"])
        scope: str = "global"
        scope_id: str | None = None

        @model_validator(mode="after")
        def _scope_named(self) -> "DataDocumentModel.Create":
            if (self.scope == "global") != (self.scope_id is None):
                raise ValueError("A global document names no chat or character; a chat or character document names one")
            return self

    # A document keeps its scope; its name and text can change.
    class Update(DataDocumentChecks, BaseModel):
        name: str | None = Field(None, min_length=1, max_length=MAX_NAME)
        text: str | None = Field(None, min_length=1, max_length=LIMITS["data_document_characters"])

    class Search(ApplicationModel.Search):
        name: StringSearchModel | None = None
        scope: StringSearchModel | None = None
        scope_id: StringSearchModel | None = None


class DataDocumentManager(AbstractBLLManager[DataDocumentModel], RouterMixin):
    _model = DataDocumentModel

    def create(self, **kwargs: Any) -> Any:
        kwargs.setdefault("scope", "global")
        kwargs.setdefault("scope_id", None)
        if kwargs["scope_id"] is not None:
            manager = ChatManager if kwargs["scope"] == "chat" else CharacterManager
            try:
                manager(requester_id=str(self.requester.id), model_registry=self.model_registry).get(
                    id=kwargs["scope_id"]
                )
            except HTTPException as error:
                raise not_yours("scope_id") from error
        return super().create(**kwargs)


# ---- generation ------------------------------------------------------------------------


class GenerateRequest(PlainModel):
    chat_id: str = Field(..., min_length=1)
    leaf_id: str | None = None
    speaker_id: str | None = None
    mode: str = "reply"
    #: Set by POST /turn: the server saves the finished reply itself (a dropped subscriber loses nothing).
    server_save: bool = False
    # AP4: this turn asked of another of the person's models, to compare (kept as another swipe).
    endpoint_id: str | None = None
    # A regeneration after the voice guard (VoiceGuard.py) caught a span: {names, span}, forbidden.
    forbid: dict[str, Any] | None = None
    # Another telling of one line (a regenerate, a story check's rewrite): its saved lines go straight under the leaf,
    # a fork beside the old telling (build85's suite, 2026-11-28: a rewrite saved after the newest line repeated the
    # story at its end, and the seat's next line forked off it).
    beside: bool = False
    # Schema-constrained (Structured.py): the model answers JSON items, streamed as item events and saved
    # by the server, one message per speaker run. Prose from a model that ignores the schema streams as deltas.
    structured: bool = False
    # Three turns undecided (the client): the narrator carries the moment, prompted wide (prompt.narrate_wide).
    narrate_wide: bool = False

    @field_validator("mode")
    @classmethod
    def _checked_mode(cls, value: Any) -> Any:
        return _one_of(value, PROMPT["modes"], "mode")


class PromptMessage(PlainModel):
    role: str
    content: str
    tokens: int


class InspectedPrompt(PlainModel):
    messages: list[PromptMessage]
    dropped: int
    tokens: int
    context_tokens: int
    max_tokens: int
    active_lore: list[str]


class InspectEnvelope(PlainModel):
    prompt: InspectedPrompt


class Summary(PlainModel):
    text: str
    #: Story turns too old to fit the window, left out of what was summarised.
    dropped: int


class SummaryEnvelope(PlainModel):
    summary: Summary


class GenRequest(PlainModel):
    """STscript's /gen and /genraw (audit gap 5): an instruction for the chat's model."""

    chat_id: str = Field(..., min_length=1)
    leaf_id: str | None = None
    speaker_id: str | None = None
    prompt: str = Field(..., min_length=1, max_length=LIMITS["gen_prompt_characters"])
    #: The instruction alone (/genraw), not after the chat's prompt.
    raw: bool = False

    @field_validator("prompt")
    @classmethod
    def _checked_prompt(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A prompt is required")
        return value.strip()


class GenRequestEnvelope(PlainModel):
    gen: GenRequest


class GenAnswer(PlainModel):
    text: str


class GenEnvelope(PlainModel):
    gen: GenAnswer


class TranslateRequest(PlainModel):
    chat_id: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1, max_length=LIMITS["translate_characters"])
    #: A language as people name it ("French", "fr-CA"): the model reads it.
    language: str = Field(..., min_length=1, max_length=LIMITS["language_characters"])


class TranslateEnvelope(PlainModel):
    translate: TranslateRequest


class ExpressionRequest(PlainModel):
    chat_id: str = Field(..., min_length=1)
    character_id: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1, max_length=LIMITS["message_characters"])


class ExpressionRequestEnvelope(PlainModel):
    expression: ExpressionRequest


class Expression(PlainModel):
    label: str | None


class ExpressionEnvelope(PlainModel):
    expression: Expression


class MoveRequest(PlainModel):
    message_id: str = Field(..., min_length=1)


class MoveRequestEnvelope(PlainModel):
    move: MoveRequest


class Moved(PlainModel):
    message_id: str


class MovedEnvelope(PlainModel):
    move: Moved


class NextTurnRequest(PlainModel):
    """Who speaks next, by the decision model (the operator, 2026-11-21)."""

    chat_id: str = Field(..., min_length=1)
    leaf_id: str | None = None


class NextTurnRequestEnvelope(PlainModel):
    next_turn: NextTurnRequest


class NextTurn(PlainModel):
    #: False (the caller keeps its turn order) without a decision model or a usable answer.
    decided: bool
    #: character, gm or pause.
    kind: str | None = None
    character_id: str | None = None


class NextTurnEnvelope(PlainModel):
    next_turn: NextTurn


class NeedsRollRequest(PlainModel):
    """Whether a character's action needs a roll, and which (the operator, 2026-11-21; DESIGN's needs_roll)."""

    chat_id: str = Field(..., min_length=1)
    leaf_id: str | None = None
    character_id: str = Field(..., min_length=1)


class NeedsRollRequestEnvelope(PlainModel):
    needs_roll: NeedsRollRequest


class NeedsRoll(PlainModel):
    #: False (no roll step) without a decision model or a usable answer.
    decided: bool
    #: none, test (the system pack's, rolled by the VTT's test) or formula (the light dice style).
    kind: str | None = None
    person_id: str | None = None
    name: str | None = None
    difficulty: str | None = None
    formula: str | None = None
    label: str | None = None
    #: "system" when the roll is the campaign's system's own test; mechanics are never a model's.
    source: str | None = None
    #: The GM's discretion (the operator, 2026-11-30): "advantage" or "disadvantage" for the VTT's test, or None.
    advantage: str | None = None


class NeedsRollEnvelope(PlainModel):
    needs_roll: NeedsRoll


class RollStakesRequest(PlainModel):
    """What a decided roll is for and what each way it falls brings, before the dice (contract roll_stakes)."""

    chat_id: str = Field(..., min_length=1)
    leaf_id: str | None = None
    character_id: str = Field(..., min_length=1)
    #: The roll as the roll line names it ("Deception (medium)").
    label: str = Field(..., min_length=1, max_length=120)


class RollStakesRequestEnvelope(PlainModel):
    roll_stakes: RollStakesRequest


class RollStakes(PlainModel):
    #: False when no stakes were written (no model, or an answer missing any of them): the roll is told as before.
    decided: bool
    goal: str = ""
    success: str = ""
    failure: str = ""
    critical_failure: str = ""
    critical_success: str = ""


class RollStakesEnvelope(PlainModel):
    roll_stakes: RollStakes


class WorldTickRequest(PlainModel):
    """In-world time passes and NPCs go about their routines (the operator, 2026-11-21)."""

    chat_id: str = Field(..., min_length=1)
    leaf_id: str | None = None
    minutes: int = Field(..., ge=1, le=525_600)
    reason: str = Field("", max_length=200)


class WorldTickRequestEnvelope(PlainModel):
    world_tick: WorldTickRequest


class WorldTick(PlainModel):
    #: True (and nothing moved) without a wiki campaign, or for anyone but its GM.
    skipped: bool
    reason: str | None = None
    now: dict[str, Any] | None = None
    moves: list[dict[str, Any]] = Field(default_factory=list)
    #: Who came into the party's scene, for the caller to narrate.
    arrivals: list[str] = Field(default_factory=list)


class WorldTickEnvelope(PlainModel):
    world_tick: WorldTick


class ClarifyRequest(PlainModel):
    """The GM's question when the person's action is ambiguous (the operator, 2026-11-21)."""

    chat_id: str = Field(..., min_length=1)
    leaf_id: str | None = None


class ClarifyRequestEnvelope(PlainModel):
    clarify: ClarifyRequest


class ClarifyEnvelope(PlainModel):
    #: The question and its options (those present), or None: nothing to ask.
    clarify: dict[str, Any] | None = None


class NpcNeededRequest(PlainModel):
    """Whether the person's latest line meets someone who must be authored first (the operator, 2026-11-22)."""

    chat_id: str = Field(..., min_length=1)
    leaf_id: str | None = None


class NpcNeededRequestEnvelope(PlainModel):
    npc_needed: NpcNeededRequest


class NpcNeeded(PlainModel):
    needed: bool
    name: str | None = None
    role: str | None = None
    reason: str = ""
    #: The campaign's existing person the figure turned out to be (not authored; now in the chat's cast).
    matched_id: str | None = None
    matched_name: str | None = None


class NpcNeededEnvelope(PlainModel):
    npc_needed: NpcNeeded


class DevelopFreeformRequest(PlainModel):
    """The seat's freeform character filled in from what the story has established (the operator, 2026-11-22)."""

    chat_id: str = Field(..., min_length=1)


class DevelopFreeformRequestEnvelope(PlainModel):
    develop_freeform: DevelopFreeformRequest


class DevelopedFreeform(PlainModel):
    developed: bool
    person_id: str | None = None
    #: The fields written (summary, entry, personality, motive, voice), or why nothing was.
    fields: list[str] = Field(default_factory=list)
    reason: str = ""


class DevelopedFreeformEnvelope(PlainModel):
    develop_freeform: DevelopedFreeform


def is_freeform(entity: Mapping[str, Any] | None) -> bool:
    """Whether a person is a freeform character: the wiki's mark (freeform, or a Freeform tag), else the
    summary the start screen gives one."""
    if entity is None:
        return False
    # The wiki's tag names (world entity rows' tags), matched without regard to case as the wiki does.
    tags = [str(tag.get("name") if isinstance(tag, Mapping) else tag).lower() for tag in entity.get("tags") or []]
    mark = str(CONTRACT["freeform"]["summary_mark"]).lower()
    return (
        entity.get("freeform") is True
        or str(CONTRACT["freeform"]["tag"]).lower() in tags
        or str(entity.get("summary") or "").strip().lower().startswith(mark)
    )


class BuilderPickRequest(PlainModel):
    """AI-assisted character creation (the operator, 2026-11-23; BuilderPick.py): the builder's open choices
    picked by the decision model from the person's concept."""

    person_id: str = Field(..., min_length=1)
    concept: str = Field(..., min_length=1, max_length=2000)
    #: The chat the calls are filed under (decision_calls), when there is one.
    chat_id: str | None = None


class BuilderPickRequestEnvelope(PlainModel):
    builder_pick: BuilderPickRequest


class BuilderPicked(PlainModel):
    #: Each choice made: {kind, trait_id, name}.
    picked: list[dict[str, str]] = Field(default_factory=list)
    #: The kinds left to the person (no answer, or one outside the options).
    left: list[str] = Field(default_factory=list)


class BuilderPickedEnvelope(PlainModel):
    builder_pick: BuilderPicked


class Present(PlainModel):
    """Who the GM's context holds present in a chat's scene (the Context panel's Here)."""

    person_ids: list[str] = Field(default_factory=list)
    #: The VTT's current scene ({id, name}), when there is one.
    scene: dict[str, Any] | None = None
    #: "vtt" when presence is the scene's tokens, "story" when it fell back to places and the recent lines.
    source: str = "story"


class PresentEnvelope(PlainModel):
    present: Present


class Processing(PlainModel):
    processing: bool
    #: generating, formatting or saving (a turn), or deciding (a decision still running); "" when idle.
    stage: str = ""
    started_at: str | None = None
    #: What a running decision is deciding, when that's what is in progress.
    purpose: str | None = None


class ProcessingEnvelope(PlainModel):
    processing: Processing


class TurnStopRequest(PlainModel):
    chat_id: str = Field(..., min_length=1)


class TurnStopRequestEnvelope(PlainModel):
    turn_stop: TurnStopRequest


class TurnStopped(PlainModel):
    chat_id: str
    #: False when no turn was running on the chat.
    stopped: bool


class TurnStoppedEnvelope(PlainModel):
    turn_stop: TurnStopped


class BattlemapRequest(PlainModel):
    """The chat's current scene drawn again as a battlemap (the GM's Regenerate map)."""

    chat_id: str = Field(..., min_length=1)


class BattlemapRequestEnvelope(PlainModel):
    battlemap: BattlemapRequest


class BattlemapDrawn(PlainModel):
    scene_id: str | None = None
    background_url: str | None = None
    #: Why nothing was drawn, when nothing was.
    reason: str = ""


class BattlemapDrawnEnvelope(PlainModel):
    battlemap: BattlemapDrawn


#: Battlemaps being drawn in the background of a turn (kept so none is collected mid-draw).
_BATTLEMAP_TASKS: set[asyncio.Task[Any]] = set()


class CampaignMode(PlainModel):
    campaign_id: str
    #: narrative, mechanical or hybrid; None when the campaign has no frame that says.
    resolution_mode: str | None = None


class CampaignModeEnvelope(PlainModel):
    campaign_mode: CampaignMode


class LabelLinesRequest(PlainModel):
    """Each line of a saved story message labelled by the decision model (the operator, 2026-11-22)."""

    chat_id: str = Field(..., min_length=1)
    message_id: str = Field(..., min_length=1)


class LabelLinesRequestEnvelope(PlainModel):
    label_lines: LabelLinesRequest


class LabelLinesEnvelope(PlainModel):
    #: {labels: [{index, kind, text, actor_id, actor_name, target_name, manner, icon}]}
    label_lines: dict[str, Any]


class SpeechOptionsRequest(PlainModel):
    """How a speaker may speak here, and to whom (the operator, 2026-11-22: setting-dependent manners)."""

    chat_id: str = Field(..., min_length=1)
    speaker_id: str = Field(..., min_length=1)


class SpeechOptionsRequestEnvelope(PlainModel):
    speech_options: SpeechOptionsRequest


class SpeechOptionsEnvelope(PlainModel):
    #: {manners: [{id, label, reaches}], present: [{id, name}], remote: [{id, name, via}]}
    speech_options: dict[str, Any]


class AuthorNpcRequest(PlainModel):
    chat_id: str = Field(..., min_length=1)
    leaf_id: str | None = None
    name: str = Field(..., min_length=1, max_length=MAX_NAME)
    role: str = Field("", max_length=200)


class AuthorNpcRequestEnvelope(PlainModel):
    author_npc: AuthorNpcRequest


class MapStepRequest(PlainModel):
    """The map follows the story's movements (the operator, 2026-11-21)."""

    chat_id: str = Field(..., min_length=1)
    leaf_id: str | None = None


class MapStepRequestEnvelope(PlainModel):
    map_step: MapStepRequest


class MapStep(PlainModel):
    skipped: bool
    reason: str | None = None
    #: Each move applied: person_id, from, to and to_name.
    moves: list[dict[str, Any]] = Field(default_factory=list)
    #: The banner's place, server truth: where the seat's character is after the round ({id, name, chain:
    #: its places up to the top, nearest first, for the subtitle}), or None.
    seat_location: dict[str, Any] | None = None
    #: Whether this round moved the seat's character on the wiki (no longer the banner's cue).
    seat_moved: bool = False
    #: Show the banner (the operator, 2026-11-23): the VTT's current scene isn't the one this chat last saw.
    scene_changed: bool = False
    #: The VTT's current scene ({id, name}), when there is one.
    scene: dict[str, Any] | None = None
    #: Who the round's lines took off the scene or brought onto it: {person_id, name, change: "left" |
    #: "arrived", applied: whether the VTT moved the token} (the operator, 2026-11-23).
    scene_moves: list[dict[str, Any]] = Field(default_factory=list)


class MapStepEnvelope(PlainModel):
    map_step: MapStep


class RewindPlaceRequest(PlainModel):
    """A campaign rewound to a line (edit and redo from it): the party back where it was then (build89's suite, The
    Lair of Ashmaw's beetle-fight fork: the story went back to the slag heaps, the party stayed at the hoard the main
    line had reached, and the fight found "no foe on the scene")."""

    chat_id: str = Field(..., min_length=1)
    #: The line the story goes on from: the place is the latest location banner on its branch up to it.
    leaf_id: str | None = None


class RewindPlaceRequestEnvelope(PlainModel):
    rewind_place: RewindPlaceRequest


class RewindPlace(PlainModel):
    #: The banner's place and its location, when it is one of the campaign's.
    place: str | None = None
    location_id: str | None = None
    #: Each person moved back there.
    moved: list[str] = Field(default_factory=list)
    reason: str | None = None


class RewindPlaceEnvelope(PlainModel):
    rewind_place: RewindPlace


class StatusLineRequest(PlainModel):
    """A campaign's spoiler-safe status line, rewritten (the operator, 2026-11-21)."""

    chat_id: str = Field(..., min_length=1)
    leaf_id: str | None = None


class StatusLineRequestEnvelope(PlainModel):
    status_line: StatusLineRequest


class StatusLineText(PlainModel):
    text: str
    #: How many stances the call changed.
    stances: int = 0


class StatusLineEnvelope(PlainModel):
    status_line: StatusLineText


class EnsurePersonRequest(PlainModel):
    """Someone the narrator voiced who isn't a person yet (the operator's play-test: the barkeep)."""

    chat_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1, max_length=MAX_NAME)
    line: str = Field("", max_length=2000)


class EnsurePersonRequestEnvelope(PlainModel):
    ensure_person: EnsurePersonRequest


class EnsuredPerson(PlainModel):
    id: str
    name: str
    created: bool = False


class EnsurePersonEnvelope(PlainModel):
    ensure_person: EnsuredPerson


class CutRequest(PlainModel):
    """STscript's /cut (audit gap 5): the messages to take out, all of one chat."""

    message_ids: list[str] = Field(..., min_length=1, max_length=LIMITS["cut_messages"])


class CutRequestEnvelope(PlainModel):
    cut: CutRequest


class CutEnvelope(PlainModel):
    cut: CutRequest


# What a message is, as against where it sits in the tree: what moving it up swaps with its parent (A9).
MOVED_FIELDS = (
    "role",
    "channel",
    "speaker_character_id",
    "swipes",
    "swipe_index",
    "bookmarked",
    "images",
    "x_carded",
    "hidden",
    "generated",
)


class PictureRequest(PlainModel):
    """What to draw (A30): a scene or a background for ``chat_id``, or a portrait of ``character_id``."""

    kind: str = "scene"
    chat_id: str | None = Field(None, min_length=1)
    character_id: str | None = Field(None, min_length=1)
    leaf_id: str | None = None
    prompt: str = Field("", max_length=CONTRACT["picture"]["prompt_characters"])

    @field_validator("kind")
    @classmethod
    def _known_kind(cls, kind: str) -> str:
        if kind not in CONTRACT["picture"]["kinds"]:
            raise ValueError(f"kind is one of {', '.join(CONTRACT['picture']['kinds'])}")
        return kind

    @model_validator(mode="after")
    def _names_its_subject(self) -> "PictureRequest":
        if (self.kind == "portrait" and self.character_id is None) or (
            self.kind != "portrait" and self.chat_id is None
        ):
            raise ValueError("A portrait names a character_id; a scene or background a chat_id")
        return self


class PictureRequestEnvelope(PlainModel):
    picture: PictureRequest


class Picture(PlainModel):
    prompt: str
    image: str


class PictureEnvelope(PlainModel):
    picture: Picture


class SearchRequest(PlainModel):
    query: str = Field(..., min_length=1, max_length=SEARCH_QUERY_CHARACTERS)

    @field_validator("query")
    @classmethod
    def _not_blank(cls, query: str) -> str:
        if not query.strip():
            raise ValueError("A query is required")
        return query.strip()


class SearchRequestEnvelope(PlainModel):
    search: SearchRequest


class SearchResultItem(PlainModel):
    title: str
    url: str
    snippet: str


class SearchAnswer(PlainModel):
    query: str
    results: list[SearchResultItem]
    context: str


class SearchEnvelope(PlainModel):
    search: SearchAnswer


class SpeechRequest(PlainModel):
    text: str = Field(..., min_length=1, max_length=SPEECH["text_characters"])
    voice: str | None = Field(None, min_length=1, max_length=SPEECH["voice_characters"])
    #: Who says it (a wiki person): their tts_voice reads it when no voice is given (the operator,
    #: 2026-11-23: "A voice per character").
    speaker_id: str | None = Field(None, min_length=1)
    speed: float = Field(1.0, ge=SPEECH["speed_range"][0], le=SPEECH["speed_range"][1])
    #: How it is said (contract speech.$style): a say line's manner, and what its speaker does as they say it.
    manner: str | None = Field(None, max_length=16)
    cue: str | None = Field(None, max_length=SPEECH["cue_characters"])

    @field_validator("text")
    @classmethod
    def _something_to_say(cls, value: str) -> str:
        if value.strip() == "":
            raise ValueError("There is nothing to read aloud")
        return value


class SpeechRequestEnvelope(PlainModel):
    speech: SpeechRequest


class Speech(PlainModel):
    audio: str


class SpeechEnvelope(PlainModel):
    speech: Speech


class PingRequest(PlainModel):
    endpoint_id: str = Field(..., min_length=1)


class PingRequestEnvelope(PlainModel):
    ping: PingRequest


class Ping(PlainModel):
    ok: bool
    latency_ms: int
    status: int | None
    has_model: bool | None
    detail: str


class PingEnvelope(PlainModel):
    ping: Ping


PING_TIMEOUT_SECONDS = 8.0


def images_url(base_url: str) -> str:
    """The address a server draws pictures at (OpenAI-compatible ``POST /images/generations``)."""
    return re.sub(r"/(chat/)?completions$", "", base_url.rstrip("/")) + "/images/generations"


def picture_of(answer: Any) -> str | None:
    """The picture in an image model's answer, as a data URL: its ``b64_json``, or a ``url`` that is
    already a data URL. A link elsewhere is not fetched (the server never follows a model's links)."""
    first = (
        answer.get("data", [None])[0]
        if isinstance(answer, dict) and isinstance(answer.get("data"), list) and answer["data"]
        else None
    )
    if not isinstance(first, dict):
        return None
    b64 = first.get("b64_json")
    if isinstance(b64, str) and b64:
        return "data:image/png;base64," + b64
    url = first.get("url")
    return url if isinstance(url, str) and url.startswith("data:image/") else None


def models_url(base_url: str) -> str:
    """The address a server lists its models at (OpenAI-compatible ``GET /models``)."""
    return re.sub(r"/(chat/)?completions$", "", base_url.rstrip("/")) + "/models"


class GenerateEnvelope(PlainModel):
    generate: GenerateRequest


def completions_url(base_url: str, api: str = "chat") -> str:
    """The endpoint's completions URL: its base with ``/chat/completions`` (``/completions`` for a text API) once."""
    # Whichever completions path it was given, the one this API takes (a text API's "/completions"
    # is also the tail of "/chat/completions", so the path is replaced, never just kept).
    path = "/chat/completions" if api == "chat" else "/completions"
    return re.sub(r"/(chat/)?completions$", "", base_url.rstrip("/")) + path


def with_images(messages: list[dict[str, str]], images: Sequence[str]) -> list[dict[str, Any]]:
    """The messages with ``images`` added to the last user message as OpenAI-style content parts
    (A44), for a vision model; unchanged when there are none."""
    if not images:
        return list(messages)
    last = max((index for index, message in enumerate(messages) if message["role"] == "user"), default=-1)
    return [
        {
            "role": message["role"],
            "content": [
                {"type": "text", "text": message["content"]},
                *({"type": "image_url", "image_url": {"url": url}} for url in images),
            ],
        }
        if index == last
        else message
        for index, message in enumerate(messages)
    ]


def macro_context(
    chat: Any, path: Sequence[Any], cast: Sequence[Mapping[str, Any]], speaker_id: str, persona: Any, model: str
) -> dict[str, Any]:
    """What SillyTavern's macros read in a reply's prompt (audit gap 1), as lib/generate.ts's
    macroContext: the speaker's card and the persona, the group, the branch's last lines, how long since
    the person's last line, the clock (UTC: the server doesn't know the person's zone), a random source,
    and the chat's variables."""
    speaker = next((character for character in cast if character["id"] == speaker_id), None)
    user_name = persona["name"] if persona is not None else DEFAULT_USER_NAME
    lines = [message for message in path if message.channel in PROMPT["story_channels"]]

    def last_of(role: str | None = None) -> Any:
        return next((message for message in reversed(lines) if role is None or message.role == role), None)

    def text_of(message: Any) -> str:
        if message is None or message.swipe_index >= len(message.swipes):
            return ""
        return str(message.swipes[message.swipe_index])

    last_user = last_of("user")
    now = datetime.now(UTC)
    chat_context: dict[str, Any] = {
        "chat_id": chat.id,
        "last_message": text_of(last_of()),
        "last_user_message": text_of(last_user),
        "last_char_message": text_of(last_of("character")),
        "last_message_id": path[-1].id if path else "",
    }
    if last_user is not None and getattr(last_user, "created_at", None) is not None:
        created = last_user.created_at if last_user.created_at.tzinfo else last_user.created_at.replace(tzinfo=UTC)
        chat_context["idle_seconds"] = max(0.0, (now - created).total_seconds())
    return {
        "group": ", ".join(character["name"] for character in cast) if len(cast) > 1 else "",
        "not_char": ", ".join([*(character["name"] for character in cast if character["id"] != speaker_id), user_name]),
        "fields": {
            "persona": persona["description"] if persona is not None else "",
            "description": speaker["description"] if speaker else "",
            "personality": speaker["personality"] if speaker else "",
            "scenario": speaker["scenario"] if speaker else "",
            "mesExamples": speaker["example_messages"] if speaker else "",
            "charPrompt": speaker["system_prompt"] if speaker else "",
            "charInstruction": speaker["post_history_instructions"] if speaker else "",
            "model": model,
        },
        "chat": chat_context,
        "now": {"epoch_ms": now.timestamp() * 1000, "utc_offset_minutes": 0},
        "random": random.random,
        "local": dict(chat.variables or {}),
    }


def upstream_request(endpoint: Any, key: str, body: dict[str, Any]) -> dict[str, Any]:
    """Where and how a model is asked (``url``, ``headers``, ``json``): an OpenAI-compatible endpoint
    as the body is; Anthropic's and Google's own APIs in their shape (audit gap 8, NativeApis.py)."""
    # The endpoint's extra request fields go last, over everything but the conversation's own.
    extra = getattr(endpoint, "extra_body", None)
    if endpoint.api in NATIVE_APIS:
        native: dict[str, Any] = native_request(endpoint.api, endpoint.base_url, key, body)
        headers = with_extra_headers(native["headers"], getattr(endpoint, "extra_headers", None))
        return {**native, "headers": headers, "json": with_extra_body(native["json"], extra)}
    return {
        "url": completions_url(endpoint.base_url, endpoint.api or "chat"),
        "headers": with_extra_headers(
            {"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})},
            getattr(endpoint, "extra_headers", None),
        ),
        "json": with_extra_body(body, extra),
    }


def as_openai_payload(api: str | None, payload: str) -> str | None:
    """A stream payload as the one reader takes it: an OpenAI-compatible endpoint's as it is; a native
    API's rewritten as an OpenAI chunk, or None when it adds nothing (audit gap 8)."""
    if api not in NATIVE_APIS:
        return payload
    rewritten: str | None = openai_payload(str(api), payload)
    return rewritten


def upstream_body(
    endpoint: Any,
    sampler: Mapping[str, Any],
    messages: list[dict[str, str]],
    mode: str,
    images: Sequence[str] = (),
    template: str | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The messages for a chat API; for a text API one prompt in the endpoint's instruct template (a
    continued reply left open), with the template's stop strings added. ``template``: the person's
    own (A17), resolved by the caller; else the endpoint's built-in one."""
    # AI Horde (A48) takes one prompt, as a text API does.
    text = endpoint.api in ("text", "horde")
    markup = template if template is not None else endpoint.instruct_template
    stop = [*sampler["stop"], *(instruct_stops(markup) if text else [])]
    return {
        "model": endpoint.model,
        **(
            {"prompt": render_instruct(messages, markup, mode == "continue")}
            if text
            # The person's last line goes last (SystemOrder.py): some templates drop a trailing system message.
            else {"messages": with_images(systems_before_last_user(messages), images)}
        ),
        "stream": True,
        "temperature": sampler["temperature"],
        "top_p": sampler["top_p"],
        "top_k": sampler["top_k"],
        "repetition_penalty": sampler["repetition_penalty"],
        # A story turn sends none (uncapped); an API that requires one gets its top (NativeApis, horde).
        **({} if sampler.get("uncapped") else {"max_tokens": sampler["max_tokens"]}),
        # A thinking model thinks briefly before a story turn, or not at all where it chokes (Thinking.py).
        **(thinking_fields(sampler.get("thinking"), sampler.get("thinking_effort")) if not text else {}),
        **({"stop": stop} if stop else {}),
        # Sent only when set (A47): servers that do not take them never see them.
        **({"logit_bias": sampler["logit_bias"]} if sampler.get("logit_bias") else {}),
        **({"negative_prompt": sampler["negative_prompt"]} if (sampler.get("negative_prompt") or "").strip() else {}),
        **({"guidance_scale": sampler["guidance_scale"]} if sampler.get("guidance_scale") is not None else {}),
        # SillyTavern's further samplers (audit gap 2): only the ones set, only to APIs that take them.
        **sampler_params(sampler.get("samplers") or {}, endpoint.api or "chat"),
    }


def delta_of(payload: str) -> str | None:
    """The text a streamed completion's ``data:`` payload adds, or None."""
    body = payload.strip()
    if not body or body == "[DONE]":
        return None
    try:
        parsed = json.loads(body)
        choice = parsed["choices"][0]
        # A chat completion's delta, or a text completion's text.
        content = choice["delta"].get("content") if "delta" in choice else choice.get("text")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None
    return content if isinstance(content, str) and content else None


def pieces_of(payload: str) -> tuple[str, str]:
    """What one ``data:`` payload carries: (reasoning a model streams apart (A45), answer text)."""
    body = payload.strip()
    if not body or body == "[DONE]":
        return "", ""
    try:
        delta = json.loads(body)["choices"][0].get("delta") or {}
        # DeepSeek, llama.cpp and vLLM name it reasoning_content; OpenRouter, reasoning.
        reasoning = (
            delta.get("reasoning_content") if delta.get("reasoning_content") is not None else delta.get("reasoning")
        )
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        reasoning = None
    return (reasoning if isinstance(reasoning, str) else ""), (delta_of(payload) or "")


class ReasoningJoiner:
    """Folds reasoning a model streams apart (A45) into the text as the contract's first reasoning
    pair, so the reply is read, stored and split like any other reasoning (lib/completionStream.ts)."""

    def __init__(self) -> None:
        self.open, self.close = CONTRACT["reasoning"]["pairs"][0]
        self.inside = False

    def take(self, payload: str) -> str | None:
        reasoning, content = pieces_of(payload)
        out = ""
        if reasoning:
            if not self.inside:
                out += self.open
            self.inside = True
            out += reasoning
        if content:
            if self.inside:
                out += self.close
            self.inside = False
            out += content
        return out or None

    def end(self) -> str | None:
        if not self.inside:
            return None
        self.inside = False
        return str(self.close)


HORDE: dict[str, Any] = CONTRACT["horde"]


def horde_body(body: Mapping[str, Any]) -> dict[str, Any]:
    """AI Horde's text job (A48), from the body a text API would get (lib/generate.ts hordeBody)."""
    stop = body.get("stop")
    params: dict[str, Any] = {
        # Horde requires a length: a story turn's (uncapped) is the top of the range.
        "max_length": body.get("max_tokens") or int(SAMPLER_RANGES["max_tokens"][1]),
        "temperature": body.get("temperature"),
        "top_p": body.get("top_p"),
        "top_k": body.get("top_k"),
        "rep_pen": body.get("repetition_penalty"),
    }
    if isinstance(stop, list) and stop:
        params["stop_sequence"] = stop
    model = body.get("model")
    return {
        "prompt": body.get("prompt"),
        "params": params,
        "models": [model] if isinstance(model, str) and model else [],
    }


async def horde_text(endpoint: Any, key: str, body: Mapping[str, Any]) -> str:
    """AI Horde (A48): the job submitted, then polled until done; its text, or the framework's 502/504."""
    base = endpoint.base_url.rstrip("/")
    headers = {
        "Content-Type": "application/json",
        "apikey": key or HORDE["anonymous_key"],
        "Client-Agent": HORDE["client_agent"],
    }
    deadline = time.monotonic() + HORDE["wait_ms"] / 1000
    try:
        async with httpx.AsyncClient(timeout=UPSTREAM_TIMEOUT_SECONDS) as client:
            submitted = await client.post(base + HORDE["submit_path"], headers=headers, json=horde_body(body))
            if submitted.status_code >= 400:
                raise HTTPException(
                    status_code=502,
                    detail={"message": f"The model endpoint answered {submitted.status_code}", "code": "model_refused"},
                )
            job = submitted.json().get("id") if isinstance(submitted.json(), dict) else None
            if not isinstance(job, str):
                raise HTTPException(
                    status_code=502, detail={"message": "The Horde gave no job", "code": "model_refused"}
                )
            while time.monotonic() < deadline:
                await asyncio.sleep(HORDE["poll_ms"] / 1000)
                status = (await client.get(base + HORDE["status_path"] + job, headers=headers)).json()
                if status.get("faulted"):
                    raise HTTPException(
                        status_code=502, detail={"message": "The Horde could not write it", "code": "model_refused"}
                    )
                if status.get("done"):
                    generations = status.get("generations") or [{}]
                    text = generations[0].get("text") if isinstance(generations[0], dict) else None
                    return text if isinstance(text, str) else ""
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(
            status_code=502, detail={"message": "The model endpoint could not be reached", "code": "model_unreachable"}
        ) from error
    raise HTTPException(status_code=504, detail={"message": "The Horde took too long", "code": "model_timeout"})


def present_people(
    chat: Any,
    playing_id: str | None,
    world: Sequence[Mapping[str, Any]],
    story_turns: Sequence[Mapping[str, Any]],
    tokens: list[str] | None = None,
) -> list[dict[str, str]]:
    """The wiki persons present in the scene beside the seat (TurnDecision.present_cast, as the Context
    panel's Here): those with a token on the VTT's current scene (scene_people), else those at the
    scene's place or in its latest lines; and those reached by vox."""
    locations = [
        {**entity, "aliases": list(entity.get("aliases") or [])}
        for entity in world
        if entity.get("kind") == "location" and not entity.get("deleted")
    ]
    # The scene is where the seat stands, by the wiki (the map step moves them), before any place the lines name (the
    # operator's Missing Merchant, 2026-12-13: Quentin went to the spice house alone and Mira, back at the house,
    # spoke).
    seat_at = next(
        (entity.get("location_id") for entity in world if playing_id is not None and entity["id"] == playing_id), None
    )
    at = seat_at or scene_location([{"text": turn["content"], "channel": "story"} for turn in story_turns], locations)
    # The campaign's people only: a setting's canon (the compendiums' creatures) is never in the scene
    # (the operator, 2026-11-22: offered a "cloud giant" in a tavern).
    persons = [
        {"id": str(entity["id"]), "name": str(entity["name"])}
        for entity in world
        if entity.get("kind") == "person"
        and not entity.get("deleted")
        and not entity.get("canon")
        and entity["id"] != playing_id
    ]
    reach = present_cast(
        persons,
        {
            "tokens": tokens,
            "scene_location": at,
            "location_parents": {location["id"]: location.get("parent_id") for location in locations},
            "person_locations": {
                entity["id"]: entity.get("location_id") for entity in world if entity.get("kind") == "person"
            },
            "recent": [
                {
                    "speaker_id": playing_id
                    if turn["role"] == "user"
                    else turn["speaker_character_id"]
                    if turn["role"] == "character"
                    else None,
                    "text": turn["content"],
                }
                for turn in story_turns
            ],
            "vox": chat.vox_ids or [],
            "party": [str(one) for one in getattr(chat, "character_ids", None) or []],
        },
    )
    return [person for person in persons if person["id"] in reach["present"]]


def scene_joiners(
    cast: Sequence[Mapping[str, Any]],
    world: Sequence[Mapping[str, Any]],
    tokens: Sequence[str] | None,
    playing_id: str | None,
) -> list[dict[str, str]]:
    """The campaign's people with a token on the current scene who aren't in the chat's cast (nor the
    seat's own character): pickable to speak, joining the cast when picked. A setting's canon never is."""
    known = {str(one["id"]) for one in cast} | ({playing_id} if playing_id else set())
    here = set(tokens or [])
    return [
        {"id": str(entity["id"]), "name": str(entity["name"])}
        for entity in world
        if entity.get("kind") == "person"
        and not entity.get("deleted")
        and not entity.get("canon")
        and str(entity["id"]) in here
        and str(entity["id"]) not in known
    ]


#: Backticks and asterisk emphasis a story model wraps lines in (never part of the story's words).
_MARKDOWN = re.compile(r"[`*]+")

#: A span a story model marks as an action (``*looks back over his shoulder*``).
_ACTION_SPAN = re.compile(r"\*+([^*\n]+?)\*+")
#: A line's credit before its words: ``Name:`` or ``Name (to X):``.
_CREDIT = re.compile(r"^\s*([^*:\"\u201c()]{1,60}?)\s*(\([^)]*\))?\s*:\s*")


def marks_apart(text: str, people: Sequence[Mapping[str, Any]], own: str | None) -> str:
    """A reply's markdown taken off with each ``*action*`` a line of its own (build60's live run, 2026-11-24, chat
    e377b927: "*Looks back over his shoulder at Brenna, rain streaming down his face*Give me a boost..." shown as
    one run-on line once the marks were gone). An action span with no subject of its own is the line's credited
    speaker's (``Name:``), else the turn's own (``own``), written ``Name looks back...``; the words around it keep
    the line's credit."""
    names = {str(one["id"]): str(one["name"]) for one in people}
    called = {
        name.casefold(): str(one["name"])
        for one in people
        for name in [str(one["name"]), *short_names(str(one["name"]))]
    }
    subjects = {*ACTIONS["subject_pronouns"], *ACTIONS["possessive_openers"], *ACTIONS["world_openers"], "i"}
    lines: list[str] = []
    for raw in text.replace("`", "").split("\n"):
        if "*" not in raw:
            lines.append(raw)
            continue
        credit = _CREDIT.match(raw)
        credited = called.get(credit.group(1).strip().casefold()) if credit is not None else None
        prefix = raw[: credit.end()].strip() if credit is not None and credited is not None else ""
        body = raw[credit.end() :] if credit is not None and credited is not None else raw
        actor = credited or names.get(own or "")
        at = 0
        # A span inside a quotation is the speaker's emphasis, never an action (the operator's Missing Merchant chat,
        # 2026-12-11: "Bad cop doesn't mean *useless* cop." saved as three lines, "Inspector Mira Kettle useless"
        # between them).
        quoted = [(one.start(), one.end()) for one in re.finditer(r"[\"\u201c][^\"\u201c\u201d]*[\"\u201d]", body)]
        spans = [one for one in _ACTION_SPAN.finditer(body) if not any(a < one.start() < b for a, b in quoted)]
        for found in [*spans, None]:
            words = (body[at : found.start()] if found is not None else body[at:]).replace("*", "").strip()
            if words:
                lines.append(f"{prefix} {words}" if prefix else words)
            if found is None:
                break
            acted = found.group(1).strip()
            # A span with its own subject ("He lifts his gaze", "Brenna's hand...", "The rain...") is read as it is.
            first = re.match(r"\W*(\w+)", acted)
            word = first.group(1).lower() if first is not None else ""
            own_subject = word in subjects or any(acted.casefold().startswith(name) for name in called)
            if acted:
                lines.append(f"{actor} {acted[:1].lower()}{acted[1:]}" if actor and not own_subject else acted)
            at = found.end()
    return "\n".join(lines)


#: A line credited to someone by name: ``Name (to X, how): ...`` or ``Name: "..."``.
_CREDITED = re.compile(r"^\s*[A-Z][\w'\u2019.-]*(?:\s+[A-Z][\w'\u2019.-]*){0,3}\s*(?:\([^)]*\)\s*:|:\s*[\"\u201c])")


def credited_runs(
    text: str,
    people: Sequence[Mapping[str, Any]],
    own: str | None = None,
    split: bool = True,
    seat: str | None = None,
) -> list[dict[str, Any]]:
    """A reply's lines as runs when it credits someone present other than its own speaker (parse_player_lines):
    each run one speaker's consecutive lines; an uncredited line is the turn's own (``own``: a character's
    turn) or the narrator's. A line credited to someone not present is cut. None when it credits no one else
    (then it's saved as it is). The operator's test-play, 2026-11-24: Mira's turn wrote Delphine's line, and
    it was saved as Mira's. Without ``split`` (the chat's multi_actor off: each speaks on their own turn), a
    line credited to anyone else is cut, never made theirs.

    Any reply is made runs whenever the action pass moves something (live run, 2026-11-24: "Old Hesk shifts his
    weight..." left as narration; "The ferry bumps..." kept as Old Hesk's), so its actions are tagged and the
    world is narration; one with nothing to move is saved as it is. "To you" is the seat's character (``seat``)."""
    _thinking, reply = split_reasoning(text)
    told = story_form(reply)
    # Markdown the story model wrapped its lines in (live run, 2026-11-24, multi_actor off: "`Old Hesk:` *He
    # finally lifts his gaze…* \"Seen…\"" saved as it was): the marks come off, and such a reply is always made
    # runs, so its actions become action lines like any other's.
    plain = _MARKDOWN.sub("", marks_apart(told, people, own))
    items = parse_player_lines(plain, people)
    credits_others = any(item.get("speaker_id") and str(item["speaker_id"]) != own for item in items)
    names = {str(one["id"]): str(one["name"]) for one in people}
    # Each line as the model wrote it, by who it credits: a stray line is kept in its own words, never as the turn's.
    written = [(line_speaker(line, people), line.strip()) for line in plain.splitlines() if line.strip()]
    runs: list[dict[str, Any]] = []
    untouched: set[int] = set()
    retargeted = False
    for item in items:
        # A line in a credited form for someone who isn't here ("Orrin Halloway (to Mira Kettle): ...") is not theirs to
        # say here, and one credited to another when each speaks on their own turn (not ``split``) is not made theirs:
        # each is kept as the turn's own text, flagged (the operator, 2026-12-13: nothing is cut on its own).
        stray: tuple[str, str] | None = None
        if not item.get("speaker_id") and _CREDITED.match(str(item.get("text") or "")):
            stray = ("absent_speaker", str(item.get("text") or ""))
        speaker = str(item["speaker_id"]) if item.get("speaker_id") else own
        if speaker is not None and speaker != own and (not split or speaker not in names):
            said = str(item.get("text") or "")
            as_written = next((line for who, line in written if who == speaker and said in line), said)
            stray = ("voice_others" if speaker in names else "absent_speaker", as_written)
            speaker = own
        if stray is not None:
            # Kept in its own words on a run of its own, which the action-line step below never reworks (it would make
            # the line the turn's own speech).
            item = {**item, "kind": "narrate", "manner": None, "target_id": None, "target_name": None}
            item["text"] = stray[1]
        to_you = str(item.get("target_name") or "").strip().lower() == "you"
        retargeted = retargeted or bool(to_you and seat)
        line = {
            "speaker_id": speaker,
            "kind": "narrate" if speaker is None else item["kind"],
            "manner": item.get("manner") if item["kind"] == "say" else None,
            "target_id": seat if to_you and seat else item.get("target_id"),
            "target_name": None if to_you and seat else item.get("target_name"),
            "text": item["text"],
        }
        if runs and runs[-1]["speaker_id"] == speaker and stray is None and id(runs[-1]) not in untouched:
            runs[-1]["lines"].append(line)
        else:
            runs.append(
                {"speaker_id": speaker, "speaker_name": names.get(speaker or ""), "lines": [line], "flags": None}
            )
        if stray is not None:
            runs[-1]["flags"] = with_flag(runs[-1]["flags"], stray[0], [stray[1]])
            untouched.add(id(runs[-1]))
    kept = [run for run in runs if any(str(line["text"]).strip() for line in run["lines"])]
    if not kept:
        return []
    # Every action an action line of its actor's, in present tense (ActionLines.py); a reply with nothing to move
    # is saved as it is. A stray line's run passes as written.
    fixed: list[dict[str, Any]] = []
    moved: list[str] = []
    between: list[dict[str, Any]] = []
    for run in [*kept, None]:
        if run is None or id(run) in untouched:
            if between:
                reworked, shifted = action_lines(between, people)
                fixed, moved, between = [*fixed, *reworked], [*moved, *shifted], []
            if run is not None:
                fixed.append(run)
        else:
            between.append(run)
    found_flags = carried([run for run in kept if id(run) not in untouched])
    if fixed and found_flags:
        fixed[0] = {**fixed[0], "flags": merged(fixed[0].get("flags"), found_flags)}
    return fixed if plain != told or credits_others or moved or retargeted or found_flags or untouched else []


def template_filled(template: str, values: Mapping[str, str]) -> str:
    """A template's {{name}} placeholders filled from ``values``; an unknown one is left as it is."""
    return re.sub(r"\{\{(\w+)\}\}", lambda match: values.get(match.group(1), match.group(0)), template)


def shown_text(message: Any) -> str:
    """The alternative a message shows (its swipe at swipe_index), or "" without one."""
    swipes = list(message.swipes or [])
    return str(swipes[message.swipe_index]) if 0 <= message.swipe_index < len(swipes) else ""


def began_after(started: Any, moment: Any) -> bool:
    """Whether a time (an encounter's created_at) is after another (a line's), both read as UTC; False when either is
    missing or unreadable."""

    def utc(value: Any) -> datetime | None:
        if isinstance(value, datetime):
            found = value
        else:
            try:
                found = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except ValueError:
                return None
        return found.replace(tzinfo=UTC) if found.tzinfo is None else found.astimezone(UTC)

    one, other = (utc(started) if started else None), (utc(moment) if moment else None)
    return one is not None and other is not None and one > other


def place_on_branch(rows: Sequence[Any], leaf_id: str | None) -> str | None:
    """The latest location banner (``[location: Place | where]``, the narrator's line on a scene change) on the branch
    from the first line to ``leaf_id``, as its message's text; None without one."""
    by_id = {str(row.id): row for row in rows}
    at = by_id.get(str(leaf_id)) if leaf_id else None
    while at is not None:
        text = shown_text(at)
        first = next((line for line in text.split("\n") if line.strip()), "")
        if re.fullmatch(r"\s*\[location:\s*(.+?)\s*\]\s*", first, re.IGNORECASE):
            return text
        at = by_id.get(str(at.parent_id)) if at.parent_id else None
    return None


#: Background work a turn starts and nobody awaits (learning what it told): held so it isn't collected mid-run.
_BACKGROUND: set[asyncio.Future[Any]] = set()

#: speech_options kept for a turn per requester, chat and speaker: (the turn's start, the answer).
_SPEECH: dict[tuple[str, str, str], tuple[str, dict[str, Any]]] = {}


#: Decisions about saved lines only, never the conversation's next step: they run after the round and stopping them
#: means nothing, so they never show the chat as processing (build86's suite, 2026-11-28: a backlog of label_lines,
#: 25 to 98 s each behind the decision model's queue, kept "Deciding" and the Stop button up minutes after a round).
BACKGROUND_DECISIONS = frozenset({"label_lines", "inspiration"})


def conversation_decisions(calls: Sequence[Any]) -> list[Any]:
    """The chat's decisions still running that the conversation waits on (not the background ones)."""
    running = [call for call in calls if getattr(call, "status", "done") == "running"]
    return [call for call in running if str(getattr(call, "purpose", "")) not in BACKGROUND_DECISIONS]


def newest_below(messages: Sequence[Any], leaf_id: str) -> str:
    """The newest line that descends from `leaf_id`, following the newest child down; the leaf itself when it has
    none. A turn saves there, so lines sent while it ran are followed rather than forked beside."""
    children: dict[str, list[Any]] = {}
    for message in messages:
        if getattr(message, "deleted_at", None) is None and message.parent_id is not None:
            children.setdefault(str(message.parent_id), []).append(message)
    at = str(leaf_id)
    seen = {at}
    while children.get(at):
        newest = max(children[at], key=lambda message: message.created_at)
        at = str(newest.id)
        if at in seen:
            break
        seen.add(at)
    return at


def turn_start(messages: Sequence[Any], leaf_id: str | None, playing_id: str | None) -> str | None:
    """The id of the person's latest line on the branch to ``leaf_id`` (the turn it belongs to), or None."""
    if leaf_id is None:
        return None
    for message in reversed(branch_to(messages, leaf_id)):
        line = {"role": message.role, "speaker_character_id": message.speaker_character_id}
        if by_person(line, playing_id):
            return str(message.id)
    return None


def gm_line(turn: Mapping[str, Any], gm_seat: bool) -> bool:
    """Whether a line is the GM seat's own narration: a narrator line the person wrote. A model's reply saves
    its world sentences as narrator lines too, and those are never the GM's (Zephyrex RPG's build57 run, chat
    99a9f3c0: Old Hesk's turn ended on narration, so no pause was offered and the round gave him six turns)."""
    return gm_seat and turn["role"] == "narrator" and not turn.get("generated")


def by_person(turn: Mapping[str, Any], playing_id: str | None) -> bool:
    """Whether a line is the person's own: a user line, or, in a campaign, their seat's character line
    (the client saves a seated person's lines as the seat's; Zephyrex RPG's build37 run: no roll ever)."""
    return turn["role"] == "user" or (
        playing_id is not None and turn["role"] == "character" and turn.get("speaker_character_id") == playing_id
    )


def frame(name: str, data: dict[str, Any]) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def branch_to(messages: Sequence[Any], leaf_id: str) -> list[Any]:
    """The messages from the root to ``leaf_id``, oldest first (client/src/features/chat/branch.ts)."""
    by_id = {message.id: message for message in messages}
    path: list[Any] = []
    seen: set[str] = set()
    current = by_id.get(leaf_id)
    while current is not None and current.id not in seen:
        seen.add(current.id)
        path.append(current)
        current = by_id.get(current.parent_id) if current.parent_id is not None else None
    return list(reversed(path))


class AIChatManager(AbstractBLLManager[Any], RouterMixin):
    prefix: ClassVar[str | None] = "/v1/ai_chat"
    tags: ClassVar[list[str] | None] = ["AI Chat"]
    routes_to_register: ClassVar[list[RouteType] | None] = []

    def _manager(self, manager: type[Any]) -> Any:
        return manager(requester_id=str(self.requester.id), model_registry=self.model_registry)

    def _template_of(self, endpoint: Any) -> str | dict[str, Any]:
        """The endpoint's instruct markup: the person's own template (A17) when it names one that
        still exists, else its built-in one."""
        templates = self._manager(InstructTemplateManager)
        if getattr(endpoint, "custom_template_id", None):
            try:
                return template_fields(templates.get(id=endpoint.custom_template_id))
            except HTTPException:
                pass
        # Else the person's own template whose activation regex its model matches (audit gap 4).
        rows = templates.list()
        found = active_template(
            str(endpoint.model or ""),
            [{"id": row.id, "name": row.name, "activation_regex": row.activation_regex or ""} for row in rows],
        )
        if found is not None:
            return template_fields(next(row for row in rows if row.id == found["id"]))
        return str(endpoint.instruct_template)

    async def _memories(self, body: GenerateRequest) -> str:
        """The chat's older lines recalled by meaning (A19, Remembering.py), by the requester's model
        set to embed, and the replying character's other chats when it remembers across chats
        (AP8); nothing for the table GM, which reads only the recent table talk, and nothing for a
        request _inputs refuses."""
        if body.mode == "table" or body.leaf_id is None:
            return ""

        def read() -> tuple[Any, list[Any], str | None, list[Any]]:
            # Off the event loop (Zephyrex Server, 2026-12-02: a 2.2 s loop stall here, the chat's lines and the
            # endpoints read inline).
            chat = self._manager(ChatManager).get(id=body.chat_id)
            messages = self._manager(ChatMessageManager).list(chat_id=chat.id)
            wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
            return chat, messages, wiki, self._manager(ModelEndpointManager).list()

        try:
            chat, messages, wiki, endpoints = await asyncio.to_thread(read)
        except HTTPException:
            return ""
        # The cast and the seat from the wiki, as _inputs reads them (the composed suite).
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        playing_id, _marks = await asyncio.to_thread(play_context, str(self.requester.id), self.model_registry, chat.id)
        wanted = [*(chat.character_ids or []), *([playing_id] if playing_id is not None else [])]
        entities = await asyncio.to_thread(persons_for, self.model_registry, str(self.requester.id), wiki, wanted)
        persona = seat_person(entities, playing_id)
        # Their id too, so their own lines are named theirs in the prompt (the operator's Missing Merchant,
        # 2026-12-12: "Narrator: Quentin Ashford (to everyone): ..." read as narration given, and the story stalled).
        persona = {**persona, "id": str(playing_id)} if persona is not None and playing_id is not None else persona
        cast = {character["id"]: character for character in world_cast(entities, chat.character_ids or [])}
        if all(message.id != body.leaf_id for message in messages):
            return ""
        lines = story_lines(
            [
                {
                    "id": message.id,
                    "role": message.role,
                    "channel": message.channel,
                    "speaker_character_id": message.speaker_character_id,
                    "content": story_text(
                        message.swipes[message.swipe_index] if message.swipe_index < len(message.swipes) else ""
                    ),
                    "x_carded": bool(getattr(message, "x_carded", False)),
                    "hidden": bool(getattr(message, "hidden", False)),
                    "generated": bool(getattr(message, "generated", False)),
                }
                for message in branch_to(messages, body.leaf_id)
            ],
            persona["name"] if persona is not None else DEFAULT_USER_NAME,
            {character_id: character["name"] for character_id, character in cast.items()},
        )
        # Narrating (A20), the GM speaks: no character's memory across chats applies.
        speaker = None if body.mode == "narrate" else cast.get(body.speaker_id or next(iter(cast), ""))
        text: str = await memories_for(
            self._manager(MemoryManager),
            endpoints,
            chat.id,
            lines,
            None
            if speaker is None
            else {"id": speaker["id"], "name": speaker["name"], "extensions": speaker.get("extensions") or {}},
            lambda: self._manager(ChatManager).list(),
        )
        return text

    def _save_variables(self, chat_id: str, variables: Mapping[str, Mapping[str, str]] | None) -> None:
        """The chat's variables after a reply's macros set them (audit gap 1), written only when they
        changed (as lib/generate.ts's saveVariables)."""
        if variables is None:
            return
        chats = self._manager(ChatManager)
        if dict(variables["local"]) != dict(chats.get(id=chat_id).variables or {}):
            chats.update(chat_id, variables=dict(variables["local"]))

    def _frame_of(self, campaign_id: str | None) -> Any:
        """The campaign frame a chat names, as the prompt reads it; none for a wiki campaign (the
        composed suite) or a frame that's gone."""
        frame = frame_for(self._manager(CampaignFrameManager), campaign_id)
        if frame is not None:
            framed: Any = frame_of(frame)
        else:
            # A vault scenario is framed in the wiki campaign itself (Zephyrex RPG, 2026-11-22): its framing.
            framed = frame_from_framing(campaign_framing(self.model_registry, str(self.requester.id), campaign_id))
        # The wiki campaign's open hooks, for the GM's voices (Prompt.open_hooks_text; scen201's invented job), a framed
        # campaign's too (scen202: a scenario start always has a frame, so the hooks never reached the narrator).
        hooks = open_hooks(self.model_registry, str(self.requester.id), hooks_campaign(frame, campaign_id))
        return {**(framed or {}), "hooks": hooks} if hooks else framed

    def _inputs(
        self, body: GenerateRequest, save_timers: bool = True, purpose: str = "reply", memories: str = ""
    ) -> tuple[Any, dict[str, Any], dict[str, Any], list[str], dict[str, Any]]:
        """Everything a reply needs (_built). A decision route's build (save_timers off: it moves no lore timers) is
        reused while the chat is unchanged: a round's routes each built the same one (build91's profile, a 422-line
        chat: 5-12 s a build, about ten a turn, on a server held to one core). The chat's state is its own update
        time, its line count and its newest line's update; the copy handed out is the caller's own."""
        if save_timers:
            return self._built(body, save_timers, purpose, memories)
        from zephyrex.extensions.ai_chat.WikiReads import BUILDS, memo_key

        try:
            chat = self._manager(ChatManager).get(id=body.chat_id)
        except HTTPException:
            return self._built(body, save_timers, purpose, memories)
        lines = self._manager(ChatMessageManager)
        newest = lines.list(chat_id=body.chat_id, sort_by="updated_at", sort_order="desc", limit=1) or []
        key = memo_key(
            str(self.requester.id),
            body.model_dump_json(),
            purpose,
            memories,
            str(getattr(chat, "updated_at", "")),
            lines.count(chat_id=body.chat_id),
            str(getattr(newest[0], "updated_at", "")) if newest else "",
        )
        # Shared by every worker (the framework's SharedMemo, pickled: each read is the caller's own copy); one worker
        # builds a key while the others wait for it. What can't be pickled is handed back as built, unshared.
        made: list[tuple[Any, dict[str, Any], dict[str, Any], list[str], dict[str, Any]]] = []

        def build() -> tuple[Any, dict[str, Any], dict[str, Any], list[str], dict[str, Any]]:
            made.append(self._built(body, save_timers, purpose, memories))
            return made[-1]

        try:
            shared: tuple[Any, dict[str, Any], dict[str, Any], list[str], dict[str, Any]] = BUILDS.get_or_build(
                key, build
            )
        except (pickle.PicklingError, TypeError, AttributeError):
            return made[-1] if made else self._built(body, save_timers, purpose, memories)
        return shared

    def _built(
        self, body: GenerateRequest, save_timers: bool = True, purpose: str = "reply", memories: str = ""
    ) -> tuple[Any, dict[str, Any], dict[str, Any], list[str], dict[str, Any]]:
        """Everything a reply needs, read as the requester sees it (lib/generate.ts, step for step)."""
        started = time.monotonic()
        try:
            chat = self._manager(ChatManager).get(id=body.chat_id)
        except HTTPException as error:
            raise HTTPException(
                status_code=404,
                detail={"message": "Request searched ChatModel and could not find the required record."},
            ) from error

        # The composed suite (docs/DESIGN.md): the chat's wiki campaign's world entities are read once,
        # through the wiki's abilities, for World Info, the cast and the seat. A chat's characters are
        # wiki persons; one the campaign doesn't hold is read by id, and one that can't be read drops out.
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        playing_id, session_marks = play_context(str(self.requester.id), self.model_registry, chat.id)
        wiki_campaign = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        wanted = [*(chat.character_ids or []), *([playing_id] if playing_id is not None else [])]
        # One read of the world per turn: the turn is the person's latest line on this branch.
        # The chat's lines, read once (build91's profile: a 422-line chat took 1.4 s a read, and this read them twice).
        messages = self._manager(ChatMessageManager).list(chat_id=chat.id)
        turn = turn_start(messages, body.leaf_id, playing_id)
        entities = persons_for_turn(self.model_registry, str(self.requester.id), chat.id, turn, wiki_campaign, wanted)
        # Who the party knows by name, and how everyone else is described (WikiReads.naming_for): the prompt and
        # the line labels show a person the party hasn't learned by their description, never their name.
        # Only the seat is known by its own; the party's PCs and those known to it come from the wiki (known_names).
        # The chat's cast is everyone who has spoken, so it never makes a name known (the operator, 2026-11-26: a
        # stranger who spoke once was named from then on).
        # Only the seat is known by its own; the party's PCs and those known to it come from the wiki (known_names). The
        # chat's cast is everyone who has spoken, so it never makes a name known (the operator, 2026-11-26: a stranger
        # who spoke once was named from then on). A campaign with no party knows everyone (naming_for).
        company = [playing_id] if playing_id else []
        naming = naming_for(self.model_registry, str(self.requester.id), wiki_campaign, entities, company)
        cast = world_cast(entities, chat.character_ids or [])
        # Narrating (A20), the GM speaks, so no character is named as the speaker.
        # Translating reads no cast, so it needs no speaker.
        # The table GM speaks as the GM (the operator, 2026-11-22: an out-of-game question got a 422 and nothing).
        no_speaker = body.mode in ("narrate", "table") or (purpose == "translate" and not cast)
        speaker_id = "" if no_speaker else body.speaker_id or (cast[0]["id"] if cast else None)
        if speaker_id is None or (not no_speaker and all(character["id"] != speaker_id for character in cast)):
            raise HTTPException(
                status_code=422,
                detail={"message": "The speaker must be a character in the chat", "code": "validation_error"},
            )
        # GM secrets (E): a GM-only record reaches the GM's prompts and that person's own voice only.
        entities = world_known_to(entities, speaker_id, body.mode in ("narrate", "table"))
        cast = world_cast(entities, chat.character_ids or [])

        # Who the person speaks as: the wiki person the seat holds (the composed suite); no persona store.
        # The person they play leaves the cast the AI plays; replies read the current session.
        persona = seat_person(entities, playing_id)
        # Their id too, so their own lines are named theirs in the prompt (the operator's Missing Merchant,
        # 2026-12-12: "Narrator: Quentin Ashford (to everyone): ..." read as narration given, and the story stalled).
        persona = {**persona, "id": str(playing_id)} if persona is not None and playing_id is not None else persona
        if playing_id is not None:
            kept = set(ai_cast([character["id"] for character in cast], playing_id))
            cast = [character for character in cast if character["id"] in kept]

        if body.leaf_id is not None and all(message.id != body.leaf_id for message in messages):
            raise HTTPException(
                status_code=422,
                detail={"message": "The leaf must be a message in the chat", "code": "validation_error"},
            )
        full_path = branch_to(messages, body.leaf_id) if body.leaf_id is not None else []
        # The current session's lines only: earlier sessions reach the model as their summaries.
        path_ids = [message.id for message in full_path]
        path = full_path[session_start_index(path_ids, session_marks) :]
        story_so_far = "\n\n".join(
            part for part in ((chat.summary or "").strip(), sessions_summary(path_ids, session_marks)) if part
        )
        # The newest line's pictures go to a vision model (A44); older ones stay in the chat only.
        leaf = path[-1] if path else None
        images = list(leaf.images or []) if leaf is not None and leaf.role == "user" and leaf.channel == "ic" else []
        # A line's thinking (folded under it in the chat) is never story: not read back, scanned or compared.
        history = [
            {
                "role": message.role,
                "channel": message.channel,
                "speaker_character_id": message.speaker_character_id,
                "content": story_text(
                    message.swipes[message.swipe_index] if message.swipe_index < len(message.swipes) else ""
                ),
                "x_carded": bool(getattr(message, "x_carded", False)),
                "hidden": bool(getattr(message, "hidden", False)),
                "generated": bool(getattr(message, "generated", False)),
            }
            for message in path
        ]

        # World Info: the chat's lorebooks and each cast member's own, scanned against the branch's story.
        # What lore and the data bank scan: the story, less what the table X-carded (A25).
        story_texts = [
            turn["content"]
            for turn in history
            if turn["channel"] in PROMPT["story_channels"] and not turn["x_carded"] and not turn["hidden"]
        ]
        # World Info runs over the wiki (the composed suite): the chat's wiki campaign's entities and
        # its setting's canon, through the wiki's world_entities ability; no wiki campaign, no lore.
        # A setting's canon only where the recent story names it, never in bulk (the operator, 2026-11-22).
        recent = [
            str(turn["content"])
            for turn in history
            if turn["channel"] in set(PROMPT["story_channels"]) and not turn["x_carded"] and not turn["hidden"]
        ][-int(CONTRACT["world_lore"]["canon_reach_turns"]) :]
        # The setting's canon the turn names, through the wiki's key index (world_entities_matching); without
        # it, none (canon_in_reach keeps only the campaign's own records).
        matched = world_matching(self.model_registry, str(self.requester.id), wiki_campaign, "\n".join(recent))
        held = {str(entity.get("id")) for entity in entities}
        named_canon = [entity for entity in matched or [] if entity.get("canon") and str(entity.get("id")) not in held]
        entities = canon_in_reach(entities, "\n".join(recent)) + named_canon
        entries = world_lore_entries(entities)
        timers = self._manager(ChatLoreStateManager)
        settings = {
            "scan_depth": LORE["defaults"]["scan_depth"],
            "token_budget": LORE["defaults"]["token_budget"],
            "recursion_steps": LORE["defaults"]["recursion_steps"],
            "case_sensitive": False,
            "match_whole_words": False,
            **(chat.lore_settings or {}),
        }
        speaker_name = next((character["name"] for character in cast if character["id"] == speaker_id), "")
        lore = activate_lore(
            entries, story_texts, len(story_texts), speaker_name, timers.read(chat.id), settings, random.random
        )
        if save_timers:
            timers.save(chat.id, lore.state)
        # The turn's passages from the wiki's hybrid lore search, once a turn, after the character's card.
        passages = lore_passages(
            self.model_registry, str(self.requester.id), chat.id, turn, wiki_campaign, "\n".join(recent)
        )
        if passages:
            found = "\n\n".join(
                f"{one.get('name') or ''}: {one.get('text') or ''}".strip(": ") for one in passages if one.get("text")
            )
            heading = f"{CONTRACT['world_lore']['search_heading']}\n{found}"
            after = lore.sections.get("after_char")
            lore.sections["after_char"] = heading if not after else f"{after}\n\n{heading}"

        sampler: dict[str, Any] = {**PRESET_DEFAULTS, "stop": [], "prompt_layout": []}
        if chat.preset_id:
            preset = self._manager(GenerationPresetManager).get(id=chat.preset_id)
            sampler = {
                key: getattr(preset, key)
                for key in (
                    *PRESET_DEFAULTS.keys(),
                    "stop",
                    "prompt_layout",
                    "logit_bias",
                    "negative_prompt",
                    "guidance_scale",
                    "samplers",
                )
            }

        # The model for this request's role (A27): a model serving the role; for replies the chat's
        # own choice comes first. Otherwise the chat's model, then the default, then any.
        role = purpose if purpose != "reply" else "gm" if body.mode in ("table", "narrate") else "story"
        # Writing work is the narrator tier's, choices the decision tier's (the operator, 2026-12-04: "Everything qwen
        # does right now should be moved to the decision tier and properly atomized / phrased, or moved to the narrator
        # tier"): a summary, a status line, a translation or a freeform's fields ask the story model (contract
        # endpoint_tier).
        role = str(CONTRACT["endpoint_tier"].get(role, role))
        endpoints = self._manager(ModelEndpointManager)
        # Search sources (A42) are endpoints too, but never a model.
        every = sorted(
            (row for row in endpoints.list() if row.api not in CONTRACT["search_apis"]), key=lambda row: row.name
        )
        serving = [row for row in every if role in (row.roles or [])]
        chosen = endpoints.get(id=chat.endpoint_id) if chat.endpoint_id else None
        if chosen is not None and chosen.api in CONTRACT["search_apis"]:
            chosen = None
        asked = None
        if body.endpoint_id:
            # AP4: one of the person's own models, asked for this turn; another person's is not found.
            try:
                asked = endpoints.get(id=body.endpoint_id)
            except HTTPException as error:
                raise HTTPException(
                    status_code=404,
                    detail={"message": "Request searched ModelEndpointModel and could not find the required record."},
                ) from error
            if asked.api in CONTRACT["search_apis"]:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "message": "Validation error",
                        "code": "validation_error",
                        "errors": [{"loc": ["endpoint_id"], "msg": "A search source is not a model"}],
                    },
                )
        endpoint = (
            asked
            or (chosen if role == "story" else None)
            or next((row for row in serving if row.is_default), None)
            or next(iter(serving), None)
            or chosen
            or next((row for row in every if row.is_default), None)
            or next(iter(every), None)
        )
        if endpoint is None:
            raise HTTPException(
                status_code=409, detail={"message": "Add a model endpoint first", "code": "no_model_endpoint"}
            )
        # Narrator sliders (NarratorStyle.py, the operator 2026-11-21): a story or GM turn with no model
        # of its own named takes the endpoint nearest the chat's sliders, and never one that may not
        # narrate (under 10b, not a narrator, or not adherent enough).
        style = dict(chat.narrator_style or {})
        if purpose == "reply" and role in ("story", "gm") and asked is None and not (role == "story" and chosen):
            rows = [
                {
                    "id": row.id,
                    "model": row.model,
                    "roles": list(row.roles or []),
                    "is_default": bool(row.is_default),
                    "traits": dict(getattr(row, "traits", None) or {}),
                }
                for row in every
            ]
            current = next(one for one in rows if one["id"] == endpoint.id)
            sliders = any(isinstance(style.get(slider), (int, float)) for slider in NARRATOR_STYLE["sliders"])
            if sliders or not may_narrate(traits_of(current)):
                picked = narrator_endpoint(rows, style, None)
                endpoint = next((row for row in every if row.id == picked), endpoint)
        tuning = style_tuning(style, chat.content_rating)

        template = self._template_of(endpoint)
        frame = self._frame_of(chat.campaign_id)
        assembled = assemble_prompt(
            cast,
            speaker_id,
            persona,
            chat.author_note or "",
            history,
            int(sampler["context_tokens"]),
            int(sampler["max_tokens"]),
            {"sections": lore.sections, "at_depth": lore.at_depth},
            # The table GM's own prompt replaces this one below; it speaks as the GM, so no speaker.
            "narrate" if body.mode == "table" else body.mode,
            sampler["prompt_layout"] or [],
            chat.system_prompt or "",
            story_so_far,
            [
                {
                    key: getattr(script, key)
                    for key in (
                        "find",
                        "replace",
                        "placements",
                        "display_only",
                        "prompt_only",
                        "min_depth",
                        "max_depth",
                        "enabled",
                    )
                }
                for script in self._manager(RegexScriptManager).list()
            ],
            next((objective["text"] for objective in (chat.objectives or []) if not objective["done"]), ""),
            self._data_bank(chat, story_texts, body.mode in ("narrate", "table")),
            {"content_rating": chat.content_rating, "lines": chat.lines or [], "veils": chat.veils or []},
            # The table's notes, and the latest thefts as reminders (contract story_checks.$theft).
            [*(chat.table_notes or []), *theft_notes(getattr(chat, "story_state", None))],
            frame,
            scenario_of(self._manager(ScenarioManager).get(id=chat.scenario_id)) if chat.scenario_id else None,
            memories,
            macro_context(chat, path, cast, speaker_id, persona, endpoint.model),
            # A text API's own template may carry SillyTavern's context template (audit gap 4).
            template if isinstance(template, dict) and endpoint.api in ("text", "horde") else None,
            # A group's joined cards and own scenario (audit gap 6).
            chat.group_settings or {},
            # The chat's /inject injections (audit gap 5).
            chat.injections or [],
            forbid=body.forbid,
            # Whom the party knows only by sight is named so through the whole prompt (Naming.py).
            naming=naming,
            # Grounded state (Dispositions.py): who is here and the stances this voice reads.
            scene=scene_state(
                [
                    *(
                        [
                            {
                                "id": playing_id,
                                "name": persona["name"],
                                "line": one_line(persona.get("description") or ""),
                            }
                        ]
                        if persona is not None and playing_id is not None
                        else []
                    ),
                    *[
                        {"id": character["id"], "name": character["name"], "line": one_line(character["description"])}
                        for character in cast
                    ],
                ],
                dict(chat.dispositions or {}),
                None if body.mode == "narrate" else speaker_id,
            ),
            # The sliders' lines: the narrator reads the length and the tone; a voice, the length.
            style=" ".join(
                line for line in [tuning["length"], *(tuning["tones"] if body.mode == "narrate" else [])] if line
            ),
            # Party members know each other (the operator, 2026-11-21): roster, relationships, briefing.
            party=party_text(
                party_of(entities, chat.character_ids or [], playing_id),
                None if body.mode == "narrate" else speaker_id,
                entities,
                party_briefing(entities),
            ),
            narrate_wide=body.narrate_wide,
        )
        if body.mode == "table":
            # The table GM (A11, A20) reads the table talk, with the story for reference only.
            assembled = table_gm_prompt(
                cast,
                persona,
                history,
                int(sampler["context_tokens"]),
                int(sampler["max_tokens"]),
                story_so_far,
                {"content_rating": chat.content_rating, "lines": chat.lines or [], "veils": chat.veils or []},
                chat.table_notes or [],
                frame,
                forbid=body.forbid,
            )
        if purpose == "reply":
            # Group stop strings (Group.py): a reply ends where it starts another speaker's line.
            stops = group_stops(
                body.mode,
                "" if body.mode == "impersonate" else speaker_name,
                [character["name"] for character in cast],
                persona["name"] if persona is not None else DEFAULT_USER_NAME,
                # The most recent speakers first, for the four stops there are.
                [
                    character["name"]
                    for turn in reversed(history)
                    if turn["role"] == "character"
                    for character in cast
                    if character["id"] == turn["speaker_character_id"]
                ],
            )
            sampler = {**sampler, "stop": list(dict.fromkeys([*sampler["stop"], *stops]))}
            # No token ceiling on a story turn (the operator, 2026-11-21: "Quit it with the response token
            # limits, it cuts shit off more than it helps"): length is the prompt's and the verbosity
            # slider's wording; complete_text guards a stream that truly ends mid-sentence. The narrator
            # sliders' humour warms the temperature (NarratorStyle.py).
            traits = traits_of({"model": endpoint.model, "traits": dict(getattr(endpoint, "traits", None) or {})})
            sampler = {
                **sampler,
                "uncapped": True,
                # A thinking model thinks before the story, shown folded under the line (the operator,
                # 2026-11-22); one whose traits say it chokes (thinking: false) writes without it (Thinking.py).
                "thinking": thinking_mode(traits),
                "thinking_effort": traits.get("reasoning_effort"),
                "temperature": float(sampler["temperature"]) + float(tuning["temperature_delta"]),
                # min_p, not penalties (the operator, 2026-11-22: a 5,684-character run-on sentence and a synonym
                # spiral on cydonia): repetition, frequency and presence penalties over a long uncapped reply
                # penalise "." and "," and every word used, so the model can't close a sentence and reaches
                # for ever rarer synonyms. Replays are handled by the replay guard. The preset's own win.
                "samplers": {**PROMPT["story_samplers"], **(sampler.get("samplers") or {})},
            }
        key = decrypt_secret(endpoint.api_key) if endpoint.api_key else ""
        # "Start reply with" (audit gap 3): a text API carries on from it, as from a reply being continued.
        # Anthropic's and Google's own APIs (audit gap 8) take no pictures yet.
        request = upstream_request(
            endpoint,
            key,
            upstream_body(
                endpoint,
                sampler,
                assembled.messages,
                "continue" if assembled.prefill else body.mode,
                () if endpoint.api in NATIVE_APIS else images,
                template,
            ),
        )
        context = {
            "chat": chat,
            "playing_id": playing_id,
            "speaker_id": speaker_id or None,
            "cast": cast,
            "persona": persona,
            "history": history,
            "endpoint": endpoint,
            "key": key,
            "template": template,
            # Where a background is set (the composed suite): the wiki location the story names last,
            # else the chat's own scenario.
            "place": background_place(entities, history, str((chat.group_settings or {}).get("scenario") or "")),
            # The wiki's world as this voice may know it, for decided turns' presence.
            "world": entities,
            "naming": naming,
            # The campaign's game system: the speech forms a structured turn offers.
            "system": (frame or {}).get("system"),
        }
        # Where a turn's seconds go (the operator, 2026-11-22: about two minutes before the first token).
        logger.info("inputs %s (%s): %.1fs", body.mode, purpose, time.monotonic() - started)
        return assembled, request, sampler, lore.active, context

    @custom_route(
        method="POST",
        path="/prompt",
        input_model=GenerateEnvelope,
        output_model=InspectEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="What the model would be given for this request, without asking it (the context inspector)",
    )
    async def prompt_route(self, body: GenerateEnvelope) -> InspectEnvelope:
        # A preview: the lore timers do not move and no chat model is asked (a model set to embed may
        # be, to recall the chat's older lines, A19).
        assembled, _request, sampler, active, _context = await asyncio.to_thread(
            self._inputs, body.generate, save_timers=False, memories=await self._memories(body.generate)
        )
        messages = [PromptMessage(**message, tokens=estimate_tokens(message)) for message in assembled.messages]
        return InspectEnvelope(
            prompt=InspectedPrompt(
                messages=messages,
                dropped=assembled.dropped,
                tokens=sum(message.tokens for message in messages),
                context_tokens=int(sampler["context_tokens"]),
                max_tokens=int(sampler["max_tokens"]),
                active_lore=active,
            )
        )

    @custom_route(
        method="POST",
        path="/gen",
        input_model=GenRequestEnvelope,
        output_model=GenEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="STscript's /gen and /genraw: the chat's model's answer to an instruction (audit gap 5)",
    )
    async def gen_route(self, body: GenRequestEnvelope) -> GenEnvelope:
        asked = body.gen
        assembled, _request, sampler, _active, context = await asyncio.to_thread(
            self._inputs,
            GenerateRequest(chat_id=asked.chat_id, leaf_id=asked.leaf_id, speaker_id=asked.speaker_id),
            save_timers=False,
        )
        messages = gen_messages(
            [] if asked.raw else assembled.messages, asked.prompt, asked.raw, assembled.prefill or ""
        )
        return GenEnvelope(gen=GenAnswer(text=await self._ask(context, sampler, messages)))

    @custom_route(
        method="POST",
        path="/summarize",
        input_model=GenerateEnvelope,
        output_model=SummaryEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="A summary of the branch so far, written by the chat's model, for the person to keep or edit (A19)",
    )
    async def summarize_route(self, body: GenerateEnvelope) -> SummaryEnvelope:
        # Nothing is written: the person saves the summary to the chat like any other edit.
        _assembled, _request, sampler, _active, context = await asyncio.to_thread(
            self._inputs, body.generate, save_timers=False, purpose="summary"
        )
        asked = summary_prompt(
            context["cast"],
            context["persona"],
            context["history"],
            int(sampler["context_tokens"]),
            int(sampler["max_tokens"]),
        )
        text = await self._ask(context, sampler, asked.messages)
        return SummaryEnvelope(summary=Summary(text=text, dropped=asked.dropped))

    @custom_route(
        method="POST",
        path="/translate",
        input_model=TranslateEnvelope,
        output_model=TranslateEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="A message translated by the chat's model, for display only (A43)",
    )
    async def translate_route(self, body: TranslateEnvelope) -> TranslateEnvelope:
        asked = body.translate
        _assembled, _request, sampler, _active, context = await asyncio.to_thread(
            self._inputs, GenerateRequest(chat_id=asked.chat_id), save_timers=False, purpose="translate"
        )
        text = await self._ask(context, sampler, translate_prompt(asked.text, asked.language))
        return TranslateEnvelope(translate=TranslateRequest(chat_id=asked.chat_id, text=text, language=asked.language))

    @custom_route(
        method="POST",
        path="/status_line",
        input_model=StatusLineRequestEnvelope,
        output_model=StatusLineEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="The campaign's one spoiler-safe status line, rewritten by the summary model and kept",
    )
    async def status_line_route(self, body: StatusLineRequestEnvelope) -> StatusLineEnvelope:
        asked = body.status_line
        chat = self._manager(ChatManager).get(id=asked.chat_id)
        _assembled, _request, sampler, _active, context = await asyncio.to_thread(
            self._inputs,
            GenerateRequest(chat_id=asked.chat_id, leaf_id=asked.leaf_id),
            save_timers=False,
            purpose="summary",
        )
        story = set(PROMPT["story_channels"])
        lines = [
            strip_markup(turn["content"])
            for turn in context["history"]
            if turn["channel"] in story and not turn["x_carded"] and not turn["hidden"]
        ]
        # The same call keeps the stances (Dispositions.py): no extra model call.
        parsed = parse_status(await self._ask(context, sampler, status_messages(chat.summary or "", lines)))
        text = str(parsed["line"])
        if not text:
            raise HTTPException(status_code=502, detail={"message": "The model gave no line", "code": "model_refused"})
        people = [entity for entity in context["world"] if entity.get("kind") == "person"]
        dispositions = apply_stances(dict(chat.dispositions or {}), parsed["updates"], people)
        self._manager(ChatManager).update(chat.id, status_line=text, dispositions=dispositions)
        return StatusLineEnvelope(status_line=StatusLineText(text=text, stances=len(parsed["updates"])))

    def _data_bank(self, chat: Any, story: list[str], gm: bool) -> str:
        """The data bank's notes for this turn (A41), from the wiki (the composed suite, mapping item 4):
        the chat's wiki campaign's documents, through the wiki's campaign_documents ability."""
        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        documents = campaign_documents(self.model_registry, str(self.requester.id), wiki)
        # The extension modules are imported by the framework at run time, so mypy sees them as Any.
        text: str = data_bank_text(wiki_document_texts(documents, gm), story)
        return text

    @custom_route(
        method="POST",
        path="/ping",
        input_model=PingRequestEnvelope,
        output_model=PingEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Whether a model's server answers, how quickly, and whether it offers the model (A28)",
    )
    async def ping_route(self, body: PingRequestEnvelope) -> PingEnvelope:
        # A check, not a request for work: a server that cannot be reached is ok=false, never an error.
        endpoint = self._manager(ModelEndpointManager).get(id=body.ping.endpoint_id)
        key = decrypt_secret(endpoint.api_key) if endpoint.api_key else ""
        started = time.monotonic()
        try:
            # Anthropic's and Google's own APIs (audit gap 8) list their models in their own shape.
            listing: dict[str, Any] = (
                native_models_request(endpoint.api, endpoint.base_url, key)
                if endpoint.api in NATIVE_APIS
                else {
                    "url": models_url(endpoint.base_url),
                    "headers": {"Authorization": f"Bearer {key}"} if key else {},
                }
            )
            url: str = listing["url"]
            headers: dict[str, str] = listing["headers"]
            async with httpx.AsyncClient(timeout=PING_TIMEOUT_SECONDS) as client:
                answer = await client.get(url, headers=headers)
        except httpx.HTTPError:
            latency = int((time.monotonic() - started) * 1000)
            return PingEnvelope(
                ping=Ping(
                    ok=False, latency_ms=latency, status=None, has_model=None, detail="The server could not be reached"
                )
            )
        latency = int((time.monotonic() - started) * 1000)
        try:
            answered: Any = answer.json()
        except ValueError:
            answered = None
        listed = answered.get("data") if isinstance(answered, dict) else None
        ids: list[str] | None
        if endpoint.api in NATIVE_APIS:
            ids = native_model_ids(endpoint.api, answered)
        elif isinstance(listed, list):
            ids = [str(model["id"]) for model in listed if isinstance(model, dict) and isinstance(model.get("id"), str)]
        else:
            ids = None
        ok = answer.status_code < 400
        detail = (
            ("Answered, without a model list" if ids is None else f"{len(ids)} models offered")
            if ok
            else f"Answered {answer.status_code}"
        )
        return PingEnvelope(
            ping=Ping(
                ok=ok,
                latency_ms=latency,
                status=answer.status_code,
                has_model=None if ids is None else endpoint.model in ids,
                detail=detail,
            )
        )

    @custom_route(
        method="POST",
        path="/expression",
        input_model=ExpressionRequestEnvelope,
        output_model=ExpressionEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Which of a character's sprites fits a line, chosen only from its own labels (A4)",
    )
    async def expression_route(self, body: ExpressionRequestEnvelope) -> ExpressionEnvelope:
        asked = body.expression
        labels = [row.label for row in self._manager(CharacterExpressionManager).list(character_id=asked.character_id)]
        if not labels:
            return ExpressionEnvelope(expression=Expression(label=None))
        # A decision model, when the person has one (the decide role), answers this as a choice among
        # the labels; without one, or when it gives no answer, the chat's own model is asked as before.
        deciding = self._decider()
        if deciding is not None:
            # Through _decide, so the call is kept and shown with the others (the operator, 2026-11-24).
            answers = await self._decide(
                "expression",
                asked,
                split_reasoning(asked.text)[1],
                {
                    "expression": {
                        "type": "choice",
                        "instructions": "Which feeling fits how this line is said?",
                        "criteria": labels,
                    }
                },
            )
            decided = (answers or {}).get("expression")
            if decided is not None and "choice" in decided:
                return ExpressionEnvelope(expression=Expression(label=decided["choice"]))
        _assembled, _request, sampler, _active, context = await asyncio.to_thread(
            self._inputs, GenerateRequest(chat_id=asked.chat_id), save_timers=False, purpose="summary"
        )
        try:
            answer = await self._ask(
                context, {**sampler, "max_tokens": 8}, expression_prompt(split_reasoning(asked.text)[1], labels)
            )
        except HTTPException:
            answer = ""
        return ExpressionEnvelope(expression=Expression(label=pick_option(answer, labels)))

    def _snapshot(self, asked: GenerateRequest, context: Mapping[str, Any], request: Mapping[str, Any]) -> None:
        """A reply's request as sent (the prompt, the sampler, the model), kept for review against the
        message it answered (BLL_AI_Review.py); never stops the reply."""
        from zephyrex.extensions.ai_chat.BLL_AI_Review import (  # type: ignore[import-not-found]
            GenerationSnapshotManager,
        )

        endpoint = context.get("endpoint")
        if not asked.leaf_id:
            return
        try:
            GenerationSnapshotManager(requester_id=str(self.requester.id), model_registry=self.model_registry).create(
                chat_id=asked.chat_id,
                leaf_id=str(asked.leaf_id),
                mode=str(asked.mode or ""),
                model=str(getattr(endpoint, "model", "") or ""),
                endpoint_id=getattr(endpoint, "id", None),
                request={key: value for key, value in dict(request.get("json") or {}).items() if key != "stream"},
            )
        except Exception as error:  # review records are extra: the reply goes on without one
            logger.info(f"no generation snapshot for chat {asked.chat_id}: {error}")

    async def _label_paced(
        self, asked: Any, state: str, questions: Mapping[str, Mapping[str, Any]], groups: Sequence[Sequence[int]]
    ) -> list[dict[str, dict[str, Any] | None] | None]:
        """Each group of parts' labels, a few calls out at a time on a tier other people share (contract
        reformat.decide.calls_at_once; run105, 2026-12-07: one reply's 484 calls at once held it in timeouts for two
        hours). Once one call has failed every answer is discarded, so the calls still waiting are never sent."""
        out = asyncio.Semaphore(max(1, int(REFORMAT["decide"].get("calls_at_once", 2))))
        stop = asyncio.Event()

        async def label(group: Sequence[int]) -> dict[str, dict[str, Any] | None] | None:
            async with out:
                if stop.is_set():
                    return None
                asked_here = {key: one for key, one in questions.items() if int(key.rsplit("_", 1)[1]) in group}
                answer = await self._decide("reformat", asked, state, asked_here)
                if answer is None:
                    stop.set()
                return answer

        return list(await asyncio.gather(*(label(group) for group in groups)))

    def _reformat_snapshot(
        self,
        chat: Any,
        leaf_id: str | None,
        endpoint: Any,
        prose: str,
        names: Sequence[str],
        who: Mapping[str, str],
        note: str,
        content: Any,
        attempt: int,
        seconds: float,
    ) -> None:
        """One reformat call as a generation snapshot (mode "reformat"): its input and answer, for review."""
        from zephyrex.extensions.ai_chat.BLL_AI_Review import GenerationSnapshotManager

        if not leaf_id:
            return
        try:
            GenerationSnapshotManager(requester_id=str(self.requester.id), model_registry=self.model_registry).create(
                chat_id=str(chat.id),
                leaf_id=str(leaf_id),
                mode="reformat",
                model=str(getattr(endpoint, "model", "") or ""),
                endpoint_id=getattr(endpoint, "id", None),
                request={
                    "prose": prose,
                    "names": list(names),
                    "who": dict(who),
                    "note": note,
                    "answer": content if isinstance(content, str) else None,
                    "attempt": attempt,
                    "seconds": round(seconds, 2),
                },
            )
        except Exception as error:  # review records are extra: the turn goes on without one
            logger.info(f"no reformat snapshot for chat {chat.id}: {error}")

    def _deciders(self) -> list[Any]:
        """Every model the person set to decide, the default first (decisions are spread across them)."""
        rows = sorted(
            (row for row in self._manager(ModelEndpointManager).list() if "decide" in (row.roles or [])),
            key=lambda row: (not row.is_default, row.name),
        )
        return rows

    async def _decide(
        self, purpose: str, asked: Any, state: str, questions: Mapping[str, Mapping[str, Any]]
    ) -> dict[str, dict[str, Any] | None] | None:
        """The questions' answers from the person's decision models, asked in parallel: with several models
        the questions are spread across them (the operator, 2026-11-23: "Decision models everywhere, in
        parallel"; a farm of them is coming). Each call is kept against the message it was about, so the
        client shows it under that message (BLL_AI_Review.py). None when none could be asked."""
        from zephyrex.extensions.ai_chat.BLL_AI_Review import (
            STATE_CHARACTERS,
            DecisionCallManager,
        )

        rows = self._deciders()
        if not rows or not questions:
            return None
        keys = list(questions)
        groups = [keys[index :: len(rows)] for index in range(min(len(rows), len(keys)))]
        chat_id = str(getattr(asked, "chat_id", "") or "")
        message_id = getattr(asked, "message_id", None) or getattr(asked, "leaf_id", None)

        async def one(row: Any, group: list[str]) -> dict[str, dict[str, Any] | None] | None:
            asked_here = {key: questions[key] for key in group}
            model = decide_model(row, purpose)
            calls = DecisionCallManager(requester_id=str(self.requester.id), model_registry=self.model_registry)
            kept: dict[int, str] = {}

            async def heard(event: dict[str, Any]) -> None:
                # Each try is its own record, kept while it runs and then finished (the operator, 2026-11-24:
                # "A fail should be red, with a retry stacking up beside it"). A chat that isn't the
                # person's keeps none; the answer still stands.
                if not chat_id:
                    return
                try:
                    if event["phase"] == "start":
                        made = calls.create(
                            chat_id=chat_id,
                            message_id=str(message_id) if message_id else None,
                            purpose=purpose,
                            questions=[
                                {
                                    "key": key,
                                    "type": question.get("type"),
                                    "instructions": question.get("instructions"),
                                    # The options offered, each with what it means (the operator, 2026-11-24).
                                    "options": question.get("criteria"),
                                }
                                for key, question in asked_here.items()
                            ],
                            # The end of what it read: the latest lines are what it decided on.
                            state=state[-STATE_CHARACTERS:],
                            answers={key: None for key in group},
                            model=model,
                            status="running",
                            attempt=int(event["attempt"]),
                        )
                        kept[int(event["attempt"])] = str(made.id)
                        return
                    record = kept.get(int(event["attempt"]))
                    if record is None:
                        return
                    found = event.get("answers")
                    error = event.get("error")
                    scores = dict(event.get("scores") or {})
                    recorded = {
                        key: (
                            {**dict((found or {}).get(key) or {}), "scores": scores[key]}
                            if key in scores
                            else (found or {}).get(key)
                        )
                        for key in group
                    }
                    calls.update_trusted(
                        record,
                        answers=recorded,
                        ms=int(event.get("ms") or 0),
                        # Of ms, the wait for a slot (Zephyrex RPG, 2026-11-24: is a 40 s scene step the model's?).
                        queued_ms=int(event.get("queued_ms") or 0),
                        # Why it gave nothing, never silent nulls (Zephyrex RPG's live fault, 2026-11-23).
                        error=error,
                        status="failed" if error else "done",
                    )
                except HTTPException:
                    pass

            answers, _error = await ask_decider_detailed(
                row.base_url,
                model,
                decrypt_secret(row.api_key) if row.api_key else "",
                state,
                asked_here,
                getattr(row, "extra_body", None),
                purpose in DECIDE_BACKGROUND,
                heard,
            )
            if answers is None:
                return None
            # Each answer says which model gave it, so its certainty is read at that model's level (certain).
            return {
                key: ({**dict(answer), "model": model} if isinstance(answer, Mapping) else answer)
                for key, answer in dict(answers).items()
            }

        results = await asyncio.gather(*(one(row, group) for row, group in zip(rows, groups, strict=False)))
        if all(result is None for result in results):
            return None
        merged: dict[str, dict[str, Any] | None] = {}
        for group, result in zip(groups, results, strict=True):
            for key in group:
                merged[key] = (result or {}).get(key)
        return merged

    def _decider(self) -> Any:
        """The person's model serving the decide role (the default one first), or None."""
        rows = sorted(
            (row for row in self._manager(ModelEndpointManager).list() if "decide" in (row.roles or [])),
            key=lambda row: row.name,
        )
        return next((row for row in rows if row.is_default), rows[0] if rows else None)

    def _picture_prompt(self, asked: PictureRequest) -> str:
        """What the picture route asks the image model to draw, for each kind (the lite twin's picturePrompt)."""
        if asked.kind == "portrait":
            row = self._manager(CharacterManager).get(id=asked.character_id)
            portrait: str = portrait_picture_prompt(
                {"name": row.name, "description": row.description or ""}, asked.prompt
            )
            return portrait
        _assembled, _request, _sampler, _active, context = self._inputs(
            GenerateRequest(chat_id=asked.chat_id or "", leaf_id=asked.leaf_id), save_timers=False
        )
        if asked.kind == "background":
            background: str = background_picture_prompt(
                context["cast"], context["persona"], context["history"], context["place"], asked.prompt
            )
            return background
        scene: str = scene_picture_prompt(context["cast"], context["persona"], context["history"], asked.prompt)
        return scene

    @custom_route(
        method="POST",
        path="/picture",
        input_model=PictureRequestEnvelope,
        output_model=PictureEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="A picture of a scene, a portrait or a background, drawn by a model serving the image role (A30)",
    )
    async def picture_route(self, body: PictureRequestEnvelope) -> PictureEnvelope:
        prompt = self._picture_prompt(body.picture)
        return PictureEnvelope(picture=Picture(prompt=prompt, image=await self._draw(prompt)))

    def _drawing_endpoint(self) -> Any:
        """The model the person set to draw (the default one first), or None: a chat model never draws."""
        drawing = sorted(
            (row for row in self._manager(ModelEndpointManager).list() if "image" in (row.roles or [])),
            key=lambda row: row.name,
        )
        return next((row for row in drawing if row.is_default), None) or next(iter(drawing), None)

    async def _draw(self, prompt: str) -> str:
        """A picture of the prompt from the person's drawing model, as a data URL, or the framework's error."""
        endpoint = self._drawing_endpoint()
        if endpoint is None:
            raise HTTPException(
                status_code=409, detail={"message": "Set a model to draw pictures first", "code": "no_image_model"}
            )
        key = decrypt_secret(endpoint.api_key) if endpoint.api_key else ""
        try:
            async with httpx.AsyncClient(timeout=UPSTREAM_TIMEOUT_SECONDS) as client:
                answer = await client.post(
                    images_url(endpoint.base_url),
                    headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})},
                    json=with_extra_body(
                        {
                            "model": endpoint.model,
                            "prompt": prompt,
                            "n": 1,
                            "size": getattr(endpoint, "image_size", "") or CONTRACT["picture"]["size"],
                            "response_format": "b64_json",
                        },
                        getattr(endpoint, "extra_body", None),
                    ),
                )
        except httpx.HTTPError as error:
            raise HTTPException(
                status_code=502,
                detail={"message": "The model endpoint could not be reached", "code": "model_unreachable"},
            ) from error
        if answer.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail={"message": f"The model endpoint answered {answer.status_code}", "code": "model_refused"},
            )
        try:
            image = picture_of(answer.json())
        except ValueError:
            image = None
        if image is None or len(image) > LIMITS["avatar_bytes"]:
            raise HTTPException(
                status_code=502,
                detail={"message": "The model sent no picture this app can keep", "code": "model_refused"},
            )
        return image

    @custom_route(
        method="POST",
        path="/search",
        input_model=SearchRequestEnvelope,
        output_model=SearchEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="The install's search source asked a query, as a block a chat keeps for the model (A42)",
    )
    async def search_route(self, body: SearchRequestEnvelope) -> SearchEnvelope:
        query = body.search.query
        sources = sorted(
            (row for row in self._manager(ModelEndpointManager).list() if row.api in CONTRACT["search_apis"]),
            key=lambda row: row.name,
        )
        source = next((row for row in sources if row.is_default), None) or next(iter(sources), None)
        if source is None:
            raise HTTPException(
                status_code=409, detail={"message": "Set a search source first", "code": "no_search_source"}
            )
        key = decrypt_secret(source.api_key) if source.api_key else ""
        async with httpx.AsyncClient() as client:
            results = await web_search(client, {"kind": source.api, "base_url": source.base_url, "api_key": key}, query)
        return SearchEnvelope(
            search=SearchAnswer(
                query=query,
                results=[SearchResultItem(**result) for result in results],
                context=search_context(query, results),
            )
        )

    @custom_route(
        method="POST",
        path="/speech",
        input_model=SpeechRequestEnvelope,
        output_model=SpeechEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="A line read aloud by a model serving the voice role (A29)",
    )
    async def speech_route(self, body: SpeechRequestEnvelope) -> SpeechEnvelope:
        asked = body.speech
        # Only a model the person set to speak: a chat model is never asked to.
        speaking = sorted(
            (row for row in self._manager(ModelEndpointManager).list() if "voice" in (row.roles or [])),
            key=lambda row: row.name,
        )
        endpoint = next((row for row in speaking if row.is_default), None) or next(iter(speaking), None)
        if endpoint is None:
            raise HTTPException(
                status_code=409, detail={"message": "Set a model to speak first", "code": "no_voice_model"}
            )
        key = decrypt_secret(endpoint.api_key) if endpoint.api_key else ""
        # Inflection for a model that takes speaking instructions (contract speech.$style; its traits say so).
        traits = traits_of({"model": endpoint.model, "traits": dict(getattr(endpoint, "traits", None) or {})})
        instructs = traits.get(str(SPEECH["style_trait"])) == "instructions"
        voice = asked.voice
        if voice is None:
            # A voice per character and the narrator's own (the operator, 2026-11-25): the person's tts_voice, else one
            # of the model's voices of their gender that is theirs every time; a line with no speaker, the narrator's.
            voices = await _model_voices(endpoint, key)
            if asked.speaker_id:
                rows = await asyncio.to_thread(
                    world_entities_by_id, self.model_registry, str(self.requester.id), [asked.speaker_id]
                )
                speaker = next(iter(rows), None)
                voice = str((speaker or {}).get("tts_voice") or "").strip() or None
                if voice is None:
                    voice = cast_voice(voices, str(asked.speaker_id), (speaker or {}).get("gender"))
            else:
                voice = narrator_voice(voices)
        try:
            async with httpx.AsyncClient(timeout=UPSTREAM_TIMEOUT_SECONDS) as client:
                answer = await client.post(
                    speech_url(endpoint.base_url),
                    headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})},
                    json=speech_body(
                        endpoint.model, asked.text, voice, asked.speed, asked.manner, asked.cue, instructs
                    ),
                )
        except httpx.HTTPError as error:
            raise HTTPException(
                status_code=502,
                detail={"message": "The model endpoint could not be reached", "code": "model_unreachable"},
            ) from error
        if answer.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail={"message": f"The model endpoint answered {answer.status_code}", "code": "model_refused"},
            )
        media_type = audio_type(answer.headers.get("content-type"))
        if media_type is None or not answer.content or len(answer.content) > SPEECH["audio_bytes"]:
            raise HTTPException(
                status_code=502,
                detail={"message": "The model sent no speech this app can play", "code": "model_refused"},
            )
        return SpeechEnvelope(speech=Speech(audio=audio_data_url(media_type, answer.content)))

    @custom_route(
        method="POST",
        path="/move",
        input_model=MoveRequestEnvelope,
        output_model=MovedEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Move a message up: swap it with its parent, where the parent has no other reply (A9)",
    )
    async def move_route(self, body: MoveRequestEnvelope) -> MovedEnvelope:
        messages = self._manager(ChatMessageManager)
        try:
            message = messages.get(id=body.move.message_id)
        except HTTPException as error:
            raise HTTPException(
                status_code=404,
                detail={"message": "Request searched ChatMessageModel and could not find the required record."},
            ) from error
        if message.parent_id is None:
            raise HTTPException(
                status_code=422,
                detail={"message": "The first message has nothing above it", "code": "validation_error"},
            )
        parent = messages.get(id=message.parent_id)
        # Only along one branch: with other replies under the parent, a swap would reorder their branches too.
        replies = [one for one in messages.list(chat_id=message.chat_id) if one.parent_id == parent.id]
        if len(replies) != 1:
            raise HTTPException(
                status_code=422,
                detail={"message": "Its parent has other replies, so it can't move up", "code": "validation_error"},
            )
        upper = {field: getattr(parent, field) for field in MOVED_FIELDS}
        lower = {field: getattr(message, field) for field in MOVED_FIELDS}
        # The speaker and role change places too, which a client's update may not do: the framework's
        # trusted update, for server-side operations, validates against the whole model.
        messages.update_trusted(parent.id, **lower)
        messages.update_trusted(message.id, **upper)
        return MovedEnvelope(move=Moved(message_id=parent.id))

    @custom_route(
        method="POST",
        path="/next_turn",
        input_model=NextTurnRequestEnvelope,
        output_model=NextTurnEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Who speaks next, by the decision model: a character, the GM interjecting, or a pause for the person",
    )
    async def next_turn_route(self, body: NextTurnRequestEnvelope) -> NextTurnEnvelope:
        undecided = NextTurnEnvelope(next_turn=NextTurn(decided=False))
        deciding = self._decider()
        if deciding is None:
            return undecided
        asked = body.next_turn
        chat = self._manager(ChatManager).get(id=asked.chat_id)
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        playing_id, _marks = await asyncio.to_thread(play_context, str(self.requester.id), self.model_registry, chat.id)
        _assembled, _request, _sampler, _active, context = await asyncio.to_thread(
            self._inputs,
            GenerateRequest(chat_id=asked.chat_id, leaf_id=asked.leaf_id, mode="narrate"),
            save_timers=False,
        )
        persona = context["persona"]
        player = persona["name"] if persona is not None else DEFAULT_USER_NAME
        seat = turn_seat(chat.seat, playing_id is not None)
        names = {character["id"]: character["name"] for character in context["cast"]}
        # The seat's own lines under the seat's name, never the narrator's (the operator, 2026-11-26: a decision state
        # read "Narrator: Fennick Quill (to The Barkeep): ..." for the player's own line). The seat isn't in the cast.
        if playing_id is not None:
            names.setdefault(playing_id, player)
        story = set(PROMPT["story_channels"])
        story_turns = [
            turn
            for turn in context["history"]
            if turn["channel"] in story and not turn["x_carded"] and not turn["hidden"]
        ]
        # Only those in the scene, or reached by vox, can be picked (the operator, 2026-11-21).
        world = context["world"]
        tokens = await self._scene_tokens(chat)
        # A person of the campaign with a token on the scene can be picked though not yet in the chat's cast
        # (Zephyrex RPG's live blocker, 2026-11-23: Old Hesk, on the scene, was never an option); picked,
        # they join it.
        on_scene = scene_joiners(context["cast"], world, tokens, playing_id)
        cast = [*context["cast"], *on_scene]
        if seat == "gm":
            # At the GM's table the person runs every NPC and the AI only the party (the chat's own cast): an NPC picked
            # is never voiced, and the round stopped there (build97's Tavern Start, the GM seat: Mags Thornbury picked
            # after the GM's opening, nobody answered, an hour hung).
            party = {str(one) for one in chat.character_ids or []}
            cast = [one for one in cast if str(one["id"]) in party]
        names |= {one["id"]: one["name"] for one in on_scene}
        locations = [
            {**entity, "aliases": list(entity.get("aliases") or [])}
            for entity in world
            if entity.get("kind") == "location" and not entity.get("deleted")
        ]
        at = scene_location([{"text": turn["content"], "channel": "story"} for turn in story_turns], locations)
        presence = {
            "tokens": tokens,
            "scene_location": at,
            "location_parents": {location["id"]: location.get("parent_id") for location in locations},
            "person_locations": {
                entity["id"]: entity.get("location_id") for entity in world if entity.get("kind") == "person"
            },
            "recent": [
                {
                    "speaker_id": playing_id
                    if turn["role"] == "user"
                    else turn["speaker_character_id"]
                    if turn["role"] == "character"
                    else None,
                    "text": turn["content"],
                }
                for turn in story_turns
            ],
            "vox": chat.vox_ids or [],
            "party": [str(one) for one in chat.character_ids or []],
        }
        reach = present_cast(cast, presence)
        # After the person's own line someone answers: no pause.
        # In the GM's seat the person's lines are the narration (Zephyrex RPG's live run, chat 608b169c: the
        # GM set the scene, the round paused, and the two present PCs never answered).
        after_person = bool(story_turns) and (
            by_person(story_turns[-1], playing_id) or gm_line(story_turns[-1], seat == "gm")
        )
        question, picks = turn_question(
            cast,
            chat.muted_ids or [],
            playing_id,
            seat,
            player,
            [*reach["present"], *reach["vox"]],
            after_person,
            bool(reach["vox"]),
            just_spoke=str(story_turns[-1]["speaker_character_id"])
            if story_turns
            and story_turns[-1]["role"] == "character"
            and story_turns[-1]["speaker_character_id"]
            and not by_person(story_turns[-1], playing_id)
            else None,
        )
        place = next((location["name"] for location in locations if location["id"] == at), None)

        def named(ids: list[str]) -> list[str]:
            return [names[id_] for id_ in ids if names.get(id_)]

        state = turn_state(
            [
                {
                    "name": player
                    if turn["role"] == "user"
                    else names.get(turn["speaker_character_id"] or "", PROMPT["narrator_name"])
                    if turn["role"] == "character"
                    else CONTRACT["table"]["gm_name"],
                    "text": turn["content"],
                    "own": by_person(turn, playing_id) or gm_line(turn, seat == "gm"),
                }
                for turn in story_turns
            ],
            {"place": place, "present": named(reach["present"]), "vox": named(reach["vox"])},
        )
        # Two rounds (the operator, 2026-12-13): the player's turn or the story goes on, then, if it goes on, whom.
        first = pause_question(picks, seat, player)
        if first is not None:
            paused = await self._decide("next_turn: pause", asked, state, {"next": first[0]})
            went = turn_pick((paused or {}).get("next"), first[1])
            if went is None:
                return undecided
            if went["kind"] == "pause":
                return NextTurnEnvelope(next_turn=NextTurn(decided=True, kind="pause", character_id=None))
            picks = {label: pick for label, pick in picks.items() if pick["kind"] != "pause"}
            # No one else to go on with: it is the player's turn after all.
            if not picks:
                return NextTurnEnvelope(next_turn=NextTurn(decided=True, kind="pause", character_id=None))
            question = {**question, "criteria": list(picks)}
        answers = await self._decide(
            "next_turn",
            asked,
            state,
            {"next": question},
        )
        pick = turn_pick((answers or {}).get("next"), picks)
        if pick is None:
            return undecided
        if pick.get("id") in {one["id"] for one in on_scene}:
            self._manager(ChatManager).update(chat.id, character_ids=[*(chat.character_ids or []), pick["id"]])
        return NextTurnEnvelope(next_turn=NextTurn(decided=True, kind=pick["kind"], character_id=pick.get("id")))

    @custom_route(
        method="POST",
        path="/roll_stakes",
        input_model=RollStakesRequestEnvelope,
        output_model=RollStakesEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="What a decided roll is for and what success, failure, a natural 1 and a natural 20 bring",
    )
    async def roll_stakes_route(self, body: RollStakesRequestEnvelope) -> RollStakesEnvelope:
        """The goal and the four outcomes of a roll, the summary model's from the story, said before the dice (the
        operator's Missing Merchant feedback, 2026-12-11); the threshold and the natural rolls stay the VTT's."""
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )
        from zephyrex.extensions.ai_chat.RollStakes import (  # type: ignore[import-not-found]
            blow_check,
            retry_messages,
            stakes_messages,
            stakes_of,
            stakes_story,
            struck,
        )

        none = RollStakesEnvelope(roll_stakes=RollStakes(decided=False))
        asked = body.roll_stakes
        chat = self._manager(ChatManager).get(id=asked.chat_id)
        _assembled, _request, sampler, _active, context = await asyncio.to_thread(
            self._inputs,
            GenerateRequest(chat_id=chat.id, leaf_id=asked.leaf_id, mode="narrate"),
            save_timers=False,
            purpose="summary",
        )
        persona = context["persona"]
        names = {str(character["id"]): str(character["name"]) for character in context["cast"]}
        if persona is not None and persona.get("id"):
            names.setdefault(str(persona["id"]), str(persona["name"]))
        name = names.get(asked.character_id)
        # Each way a roll goes unstaked is logged with its cause (scen195, 2026-12-13: Fennick's Persuasion on
        # calm-the-half-orc was rolled with no stakes line and nothing said why).
        if name is None:
            logger.warning("roll_stakes (chat %s): %s is not in the cast", chat.id, asked.character_id)
            return none
        lines = stakes_story(context["history"], PROMPT["story_channels"])
        # The player's character, whom someone else's roll never chooses for (the operator, 2026-12-13).
        playing_id, _marks = await asyncio.to_thread(play_context, str(self.requester.id), self.model_registry, chat.id)
        seat = names.get(str(playing_id), "") if playing_id is not None else ""
        # Asked twice before the roll goes unstaked: one failed or half answer must not leave the dice unexplained.
        stakes = None
        said = ""
        messages = stakes_messages(name, asked.label, lines, seat)
        for attempt in (1, 2):
            try:
                said = await self._ask(context, sampler, messages)
            except HTTPException as error:
                logger.warning(
                    "roll_stakes (chat %s, %s, try %d): the model failed: %s", chat.id, name, attempt, error.detail
                )
                continue
            stakes = stakes_of(said)
            if stakes is not None:
                break
            logger.warning(
                "roll_stakes (chat %s, %s, try %d): no whole answer in %d characters: %r",
                chat.id,
                name,
                attempt,
                len(said),
                said,
            )
        if stakes is None:
            return none
        # A failure that strikes someone is asked once more, its answer told back (contract roll_stakes.$blow).
        if self._decider() is not None:
            state, question = blow_check(stakes)
            if struck(await self._decide("roll_stakes: blow", asked, state, question)):
                again = None
                try:
                    again = stakes_of(await self._ask(context, sampler, retry_messages(messages, said, name)))
                except HTTPException as error:
                    logger.warning("roll_stakes (chat %s, %s): the retry failed: %s", chat.id, name, error.detail)
                if again is None:
                    logger.warning("roll_stakes (chat %s, %s): a failure strikes someone, no retry came", chat.id, name)
                else:
                    stakes = again
        return RollStakesEnvelope(roll_stakes=RollStakes(decided=True, **stakes))

    @custom_route(
        method="POST",
        path="/needs_roll",
        input_model=NeedsRollRequestEnvelope,
        output_model=NeedsRollEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Whether a character's action needs a roll and which, from the system pack or the light dice",
    )
    async def needs_roll_route(self, body: NeedsRollRequestEnvelope) -> NeedsRollEnvelope:
        undecided = NeedsRollEnvelope(needs_roll=NeedsRoll(decided=False))
        deciding = self._decider()
        if deciding is None:
            return undecided
        asked = body.needs_roll
        chat = self._manager(ChatManager).get(id=asked.chat_id)
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        playing_id, _marks = await asyncio.to_thread(play_context, str(self.requester.id), self.model_registry, chat.id)
        _assembled, _request, _sampler, _active, context = await asyncio.to_thread(
            self._inputs,
            GenerateRequest(chat_id=asked.chat_id, leaf_id=asked.leaf_id, mode="narrate"),
            save_timers=False,
        )
        persona = context["persona"]
        player = persona["name"] if persona is not None else DEFAULT_USER_NAME
        names = {character["id"]: character["name"] for character in context["cast"]}
        # The seat's own lines under the seat's name, never the narrator's (the operator, 2026-11-26: a decision state
        # read "Narrator: Fennick Quill (to The Barkeep): ..." for the player's own line). The seat isn't in the cast.
        if playing_id is not None:
            names.setdefault(playing_id, player)
        actor = player if asked.character_id == playing_id else names.get(asked.character_id)
        if actor is None:
            raise HTTPException(
                status_code=422,
                detail={"message": "The character must be in the chat", "code": "validation_error"},
            )
        mode = "narrative"
        if chat.campaign_id:
            # A chat's campaign may be a wiki campaign with no frame of the person's: narrative then.
            frame = frame_for(self._manager(CampaignFrameManager), chat.campaign_id)
            mode = getattr(frame, "resolution_mode", None) or "narrative"
        story = set(PROMPT["story_channels"])
        # The actor's latest story line: an attempt at something uncertain always gets a test.
        acted = next(
            (
                turn
                for turn in reversed(context["history"])
                if turn["channel"] in story
                and (
                    by_person(turn, playing_id)
                    if asked.character_id == playing_id
                    else turn["speaker_character_id"] == asked.character_id
                )
            ),
            None,
        )
        # Every story line is put to the decision model, never skipped unasked (the operator, 2026-11-25: "a roll
        # should've been triggered and didn't"): a plain attempt (an attempt word) has it pick the test; any other
        # action may also be no roll (the play-test: a laugh about a fireplace got a roll); speech has its own
        # instructions, ordinary talk no roll and persuading, lying or threatening a check (the scenario suite,
        # 2026-11-25: a gate guard persuaded and a troll lied to were never asked).
        # The GM's own line calling for a check ("Anyone watching him: make an Insight check", build96's Tavern Start,
        # the GM seat): each of the party is asked whether it calls on them, and for which test; the GM's call is the
        # rule.
        story_now = [turn for turn in context["history"] if turn["channel"] in story]
        called = (
            asked.character_id != playing_id
            and turn_seat(chat.seat, playing_id is not None) == "gm"
            and bool(story_now)
            and gm_line(story_now[-1], True)
        )
        if called:
            acted = story_now[-1]
        if acted is None:
            return NeedsRollEnvelope(needs_roll=NeedsRoll(decided=True, kind="none"))
        # Only the party rolls: the seat and the PCs (Party.py's rule). An NPC's act is the GM's to tell, never a check
        # of its own (scen198's Tavern Start: "Mags Thornbury tries to push herself up: Sleight of Hand", the
        # watchman's unprompted Insight, Mags's Strength deciding whether Delia helps her). A cast member with no
        # world record is judged as before.
        world_persons = {entity["id"] for entity in context["world"] if entity.get("kind") == "person"}
        party = {one["id"] for one in party_of(context["world"], chat.character_ids or [], playing_id)}
        if asked.character_id in world_persons and asked.character_id not in party:
            return NeedsRollEnvelope(needs_roll=NeedsRoll(decided=True, kind="none"))
        options = await test_options(self.model_registry, str(self.requester.id), asked.character_id)
        questions, picks = roll_questions(
            options, mode, actor, is_attempt(acted["content"]), is_speech(acted["content"])
        )
        if called and questions:
            questions = {key: one for key, one in questions.items() if key != "gate"}
            questions["roll"] = {
                **questions["roll"],
                "instructions": str(DECIDE_ROLL["called"]).replace("{{actor}}", actor),
                "criteria": {
                    DECIDE_ROLL["none"]: str(DECIDE_ROLL["descriptions"][DECIDE_ROLL["none"]]),
                    **(
                        questions["roll"]["criteria"]
                        if isinstance(questions["roll"]["criteria"], dict)
                        else {str(one): "" for one in questions["roll"]["criteria"]}
                    ),
                },
            }
            answers: dict[str, Any] | None = await self._decide(
                "needs_roll",
                asked,
                turn_state([{"name": CONTRACT["table"]["gm_name"], "text": acted["content"]}]),
                questions,
            )
            choice = ((answers or {}).get("roll") or {}).get("choice")
            if choice is None:
                return undecided
            if choice == DECIDE_ROLL["none"]:
                return NeedsRollEnvelope(needs_roll=NeedsRoll(decided=True, kind="none"))
            mode = "mechanical"
            picks = {key: one for key, one in picks.items() if key != DECIDE_ROLL["none"]}
        # No system, no roll (the operator: mechanics are never a model's).
        if not questions:
            return NeedsRollEnvelope(needs_roll=NeedsRoll(decided=True, kind="none"))
        state = turn_state(
            [
                {
                    "name": player
                    if turn["role"] == "user"
                    else names.get(turn["speaker_character_id"] or "", PROMPT["narrator_name"])
                    if turn["role"] == "character"
                    else CONTRACT["table"]["gm_name"],
                    "text": turn["content"],
                }
                for turn in context["history"]
                # Earlier rolls' lines are left out: the test was copied from them (build97's Tavern Start: searching
                # a lockbox for needles picked Stealth, 0.46 to Investigation's 0.03, after "Fennick Quill: Stealth
                # (very-easy). Rolled 22" two lines up).
                if turn["channel"] in story
                and turn["channel"] != "roll"
                and not turn["x_carded"]
                and not turn["hidden"]
            ]
        )
        # The gate is asked alone first, and which test only on a yes: each question is a whole pass over the state on
        # the decision model, so a no costs one question, not three (Self Hosted AI, 2026-11-26: ~4 s, not ~12).
        rest = {key: one for key, one in questions.items() if key != "gate"}
        if called:
            pass  # asked above, the GM's call alone
        elif "gate" in questions:
            # The gate reads the turn alone: what the actor does and says now (the d1lab, 2026-11-26: the story around
            # it drew plain turns toward a roll; AUC 0.92 on the turn).
            turn_only = turn_state([{"name": actor, "text": acted["content"]}])
            answers = await self._decide("needs_roll", asked, turn_only, {"gate": questions["gate"]})
            # A turn of words and deeds read as ordinary is read again on its deeds alone: the words outweigh them
            # (scen190 and scen191's combat-trip, 3/3: "Brakka, he's all yours!" then knocking the half-orc's mate
            # off his feet was read as talking). A roll either reading finds is made, when the deeds' reading is at
            # least as sure as the first (scen199's landlady: "slides two silver across for the broken table" beside a
            # question, read as asking at 0.51, was read again as slipping something unseen at 0.30 and rolled Sleight
            # of Hand; combat-trip's shove was 0.28 over talking's 0.25).
            lines = [line for line in str(acted["content"]).split("\n") if line.strip()]
            done = [line for line in lines if not is_speech(line)]
            if (
                done
                and len(done) < len(lines)
                and (roll_pick(answers, picks, options, mode) or {}).get("kind") == "none"
            ):
                deeds = turn_state([{"name": actor, "text": "\n".join(done)}])
                again = await self._decide("needs_roll", asked, deeds, {"gate": questions["gate"]})
                if deeds_stand(answers, again) and roll_pick(again, picks, options, mode) is None:
                    answers = again
            # A confident yes leaves the pick open until the test is chosen; a no (or an unsure yes) is already no roll.
            if (answers or {}).get("gate") and roll_pick(answers, picks, options, mode) is None:
                # Which test, among those the kind is made with (RollDecision.kind_tests).
                kind = str(((answers or {}).get("gate") or {}).get("choice") or "")
                rest = {**rest, "roll": kind_tests(rest["roll"], kind)} if "roll" in rest else rest
                answers = {**(answers or {}), **((await self._decide("needs_roll", asked, state, rest)) or {})}
        else:
            # A stated attempt rolls whatever the kind, but its test is still asked among those its kind is made with
            # (scen190, 2026-12-12: "picks the lockbox's own little lock" was asked over every test and rolled
            # Stealth). The kind is read off the turn alone, as the gate's; only a test question is narrowed by it.
            unsure: dict[str, Any] | None = None
            if "roll" in questions:
                # The attempt is in what they do: its spoken lines are left out of the kind's reading (scen191,
                # 2026-12-12: "picks the lockbox's lock" beside "Corin, look over my shoulder" read as talking).
                done = [line for line in str(acted["content"]).split("\n") if line.strip() and not is_speech(line)]
                turn_only = turn_state([{"name": actor, "text": "\n".join(done) or acted["content"]}])
                gate = {
                    "type": "choice",
                    "instructions": str(DECIDE_ROLL["gate_question"]).replace("{{actor}}", actor),
                    "criteria": dict(DECIDE_ROLL["gate_kinds"]),
                }
                read = await self._decide("needs_roll: kind", asked, turn_only, {"gate": gate})
                # An attempt word is a stated attempt only when its deeds read surely as a kind that rolls (scen199:
                # "climbs onto the bar, belches at the landlady, and pours her best ale over his own head", read as
                # lying or bluffing at 0.16, rolled Deception): otherwise that reading is the gate's, and no roll.
                if not attempt_stands(read):
                    questions, picks = roll_questions(options, mode, actor, False, is_speech(acted["content"]))
                    unsure = read or {}
                kind = str(((read or {}).get("gate") or {}).get("choice") or "")
                questions = {**questions, "roll": kind_tests(questions["roll"], kind)}
            answers = unsure if unsure is not None else await self._decide("needs_roll", asked, state, questions)
        pick = roll_pick(answers, picks, options, mode)
        if pick is None:
            return undecided
        # Someone else's words aimed at the player's character are never a check on them: the player decides how
        # their character answers (the operator, 2026-12-13: "Rolls that impede player agency? Do you even know how
        # DnD works?", on the Barkeep's Persuasion of Quentin).
        if (
            pick["kind"] != "none"
            and asked.character_id != playing_id
            and social_at_seat(str(pick.get("label") or pick.get("name") or ""), str(acted["content"]), player)
        ):
            return NeedsRollEnvelope(needs_roll=NeedsRoll(decided=True, kind="none"))
        rolled = pick["kind"] != "none"
        # The GM's discretion over the test (the operator, 2026-11-30), asked once the test is known, where the
        # system's test has advantage; a plain roll unless the call is confident.
        edge: str | None = None
        discretion = advantage_question(options, actor, str(pick.get("label") or "")) if rolled else None
        if discretion is not None:
            judged = await self._decide("needs_roll: advantage", asked, state, {"advantage": discretion})
            edge = advantage_pick((judged or {}).get("advantage"))
        return NeedsRollEnvelope(
            needs_roll=NeedsRoll(
                decided=True,
                kind=pick["kind"],
                person_id=asked.character_id if rolled else None,
                name=pick.get("name"),
                difficulty=pick.get("difficulty"),
                label=pick.get("label"),
                source=pick.get("source"),
                advantage=edge,
            )
        )

    @custom_route(
        method="POST",
        path="/world_tick",
        input_model=WorldTickRequestEnvelope,
        output_model=WorldTickEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="In-world time passes: the wiki clock moves on and NPCs go where routine and motive take them",
    )
    async def world_tick_route(self, body: WorldTickRequestEnvelope) -> WorldTickEnvelope:
        asked = body.world_tick
        chat = self._manager(ChatManager).get(id=asked.chat_id)
        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        if wiki is None:
            return WorldTickEnvelope(world_tick=WorldTick(skipped=True, reason="no wiki campaign"))
        requester = str(self.requester.id)
        reason = asked.reason.strip() or "time passes"
        clock = await advance_clock(self.model_registry, requester, wiki, asked.minutes, reason)
        if clock is None:
            return WorldTickEnvelope(world_tick=WorldTick(skipped=True, reason="only the GM moves the clock"))
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        playing_id, _marks = await asyncio.to_thread(play_context, requester, self.model_registry, chat.id)
        _assembled, _request, _sampler, _active, context = await asyncio.to_thread(
            self._inputs,
            GenerateRequest(chat_id=asked.chat_id, leaf_id=asked.leaf_id, mode="narrate"),
            save_timers=False,
        )
        world = context["world"]
        story = set(PROMPT["story_channels"])
        story_turns = [
            turn
            for turn in context["history"]
            if turn["channel"] in story and not turn["x_carded"] and not turn["hidden"]
        ]
        locations = [
            {
                "id": entity["id"],
                "name": entity["name"],
                "parent_id": entity.get("parent_id"),
                "aliases": list(entity.get("aliases") or []),
            }
            for entity in world
            if entity.get("kind") == "location" and not entity.get("deleted")
        ]
        at = scene_location([{"text": turn["content"], "channel": "story"} for turn in story_turns], locations)
        reach = present_cast(
            context["cast"],
            {
                "tokens": await self._scene_tokens(chat),
                "scene_location": at,
                "location_parents": {location["id"]: location["parent_id"] for location in locations},
                "person_locations": {
                    entity["id"]: entity.get("location_id") for entity in world if entity.get("kind") == "person"
                },
                "recent": [
                    {
                        "speaker_id": playing_id
                        if turn["role"] == "user"
                        else turn["speaker_character_id"]
                        if turn["role"] == "character"
                        else None,
                        "text": turn["content"],
                    }
                    for turn in story_turns
                ],
                "vox": chat.vox_ids or [],
            },
        )
        # The party travels with the person; those in the scene stay; the seat is the person's.
        still = [
            *reach["present"],
            *[one["id"] for one in party_of(world, chat.character_ids or [], playing_id)],
            *([playing_id] if playing_id is not None else []),
        ]
        persons = [
            {
                "id": entity["id"],
                "name": entity["name"],
                "location_id": entity.get("location_id"),
                "routine": entity.get("routine"),
                "motivations": entity.get("motivations"),
            }
            for entity in world
            if entity.get("kind") == "person" and not entity.get("deleted")
        ]
        questions, picks, fallbacks = tick_questions(persons, locations, clock, still)
        answers = None
        deciding = self._decider() if questions else None
        if deciding is not None:
            place = next((location["name"] for location in locations if location["id"] == at), None)
            answers = await self._decide(
                "world_tick",
                asked,
                tick_state(clock, place),
                questions,
            )
        moves = [
            move
            for move in tick_moves(answers, picks, fallbacks, persons)
            if await move_person(self.model_registry, requester, str(move["person_id"]), str(move["to"]), reason)
        ]
        return WorldTickEnvelope(
            world_tick=WorldTick(skipped=False, now=clock, moves=moves, arrivals=arrivals(moves, at, locations))
        )

    @custom_route(
        method="POST",
        path="/clarify",
        input_model=ClarifyRequestEnvelope,
        output_model=ClarifyEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="The GM's question when the person's action leaves its target ambiguous among those present",
    )
    async def clarify_route(self, body: ClarifyRequestEnvelope) -> ClarifyEnvelope:
        none = ClarifyEnvelope(clarify=None)
        asked = body.clarify
        chat = self._manager(ChatManager).get(id=asked.chat_id)
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        playing_id, _marks = await asyncio.to_thread(play_context, str(self.requester.id), self.model_registry, chat.id)
        if playing_id is None:
            return none
        _assembled, _request, _sampler, _active, context = await asyncio.to_thread(
            self._inputs,
            GenerateRequest(chat_id=asked.chat_id, leaf_id=asked.leaf_id, mode="narrate"),
            save_timers=False,
        )
        story = set(PROMPT["story_channels"])
        story_turns = [
            turn
            for turn in context["history"]
            if turn["channel"] in story and not turn["x_carded"] and not turn["hidden"]
        ]
        if not story_turns or not by_person(story_turns[-1], playing_id):
            return none
        persona = context["persona"]
        actor = persona["name"] if persona is not None else DEFAULT_USER_NAME
        people = [*context["cast"], {"id": playing_id, "name": actor}]
        candidates = present_people(chat, playing_id, context["world"], story_turns, await self._scene_tokens(chat))
        need = clarify_need(parse_player_lines(story_turns[-1]["content"], people), playing_id, candidates)
        deciding = self._decider() if need is not None else None
        if need is None or deciding is None:
            return none
        questions = clarify_questions(need["action"], actor, candidates)
        answers = await self._decide(
            "clarify",
            asked,
            "\n".join(turn["content"] for turn in story_turns[-6:]),
            {"ambiguous": questions["decide"]},
        )
        return ClarifyEnvelope(clarify=questions["player"]) if should_ask((answers or {}).get("ambiguous")) else none

    @custom_route(
        method="POST",
        path="/map_step",
        input_model=MapStepRequestEnvelope,
        output_model=MapStepEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="The map follows the story: whoever the latest round moved goes to a real place the GM picks",
    )
    async def map_step_route(self, body: MapStepRequestEnvelope) -> MapStepEnvelope:
        asked = body.map_step
        chat = self._manager(ChatManager).get(id=asked.chat_id)
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        requester = str(self.requester.id)
        playing_id, _marks = await asyncio.to_thread(play_context, requester, self.model_registry, chat.id)
        _assembled, _request, _sampler, _active, context = await asyncio.to_thread(
            self._inputs,
            GenerateRequest(chat_id=asked.chat_id, leaf_id=asked.leaf_id, mode="narrate"),
            save_timers=False,
        )
        story = set(PROMPT["story_channels"])
        story_turns = [
            turn
            for turn in context["history"]
            if turn["channel"] in story and not turn["x_carded"] and not turn["hidden"]
        ]
        # The latest round: from the person's last line on. In the GM's seat the person's lines are the
        # narration; with none of theirs, the latest line alone, never the whole chat (Zephyrex RPG's r47,
        # chat 6c488a84: the GM's departure line was a round of the whole chat from its opening, and Hesk
        # stayed).
        gm_seat = turn_seat(chat.seat, playing_id is not None) == "gm"
        users = [
            index for index, turn in enumerate(story_turns) if by_person(turn, playing_id) or gm_line(turn, gm_seat)
        ]
        round_turns = story_turns[users[-1] :] if users else story_turns[-1:]
        persona = context["persona"]
        actor = persona["name"] if persona is not None else DEFAULT_USER_NAME
        people = [*context["cast"], *([{"id": playing_id, "name": actor}] if playing_id is not None else [])]
        world = context["world"]
        locations = [
            {
                "id": entity["id"],
                "name": entity["name"],
                "parent_id": entity.get("parent_id"),
                "aliases": list(entity.get("aliases") or []),
                "summary": str(entity.get("summary") or ""),
            }
            for entity in world
            if entity.get("kind") == "location" and not entity.get("deleted")
        ]
        persons = [
            {"id": entity["id"], "name": entity["name"], "location_id": entity.get("location_id")}
            for entity in world
            if entity.get("kind") == "person" and not entity.get("deleted")
        ]

        # The banner marks a VTT scene change only (the operator, 2026-11-23), never a move within a scene. The
        # scene it last marked is kept on the chat, so a restart never shows it again (the operator, 2026-11-24).
        scene_before = getattr(chat, "banner_scene_id", None)

        async def answer(moves: list[dict[str, Any]], reason: str | None) -> MapStepEnvelope:
            # The banner's place is server truth (the operator, 2026-11-21), on every answer.
            place = seat_place(playing_id, persons, locations, moves)
            scene = await scene_now(
                self.model_registry, requester, wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
            )
            changed = banner_due(scene_before, scene)
            if scene is not None and str(scene["id"]) != scene_before:
                self._manager(ChatManager).update_trusted(chat.id, banner_scene_id=str(scene["id"]))
            # Who the round's lines took off the scene or brought onto it, whoever wrote them (the operator,
            # 2026-11-23: "the DM correctly moves people on the map, triggering their presence updates").
            # Whoever the movers step just sent somewhere is theirs (the build83 suite, 2026-11-27: The Boy was moved to
            # the bar's scene, then asked about as missing from the seat's and put back beside the seat, every round).
            moved = {str(move["person_id"]) for move in moves}
            scene_moves = await self._scene_moves(asked, chat, scene, round_turns, context["world"], playing_id, moved)
            # Who the party sees here, seen here now (the wiki's party sightings: the area map shows people only where
            # they were last seen).
            if scene is not None:
                await record_sightings(
                    self.model_registry,
                    str(self.requester.id),
                    wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id),
                    await self._scene_tokens(chat) or [],
                    scene.get("location_id"),
                )
            shown = {"id": str(scene["id"]), "name": scene.get("name")} if scene is not None else None
            return MapStepEnvelope(
                map_step=MapStep(
                    skipped=reason is not None,
                    reason=reason,
                    moves=moves,
                    scene_changed=changed,
                    scene=shown,
                    scene_moves=scene_moves,
                    **place,
                )
            )

        moving = movers([item for turn in round_turns for item in parse_player_lines(turn["content"], people)])
        if not moving:
            return await answer([], "nobody moved")
        questions, picks, fallbacks = map_questions(moving, persons, locations)
        # Beside the world's places, one the story names that the world doesn't have yet, made when picked (contract
        # map_step.$new_place), as a new speaker is.
        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        if wiki:
            for mover in moving:
                if mover["id"] in questions:
                    label, about = str(CONTRACT["map_step"]["new_place"]), str(CONTRACT["map_step"]["new_place_about"])
                    asked_of = questions[mover["id"]]
                    questions[mover["id"]] = {**asked_of, "criteria": {**asked_of["criteria"], label: about}}
                    picks[mover["id"]] = {**picks[mover["id"]], label: NEW_PLACE}
        if not questions:
            return await answer([], "nowhere to go")
        deciding = self._decider()
        if deciding is None:
            return await answer([], "no decision model")
        answers = await self._decide(
            "map_step",
            asked,
            "\n".join(turn["content"] for turn in round_turns),
            questions,
        )
        # A mover goes only on a confident call (contract decide_certainty "map_step: move"), or to a place their own
        # line names, or out when the decider surely reads them gone (contract map_step.$unsure_moves); else stays.
        raw = answers
        answers = unsure_moves(
            raw,
            sure_moves(answers, picks, float(CONTRACT["decide_certainty"]["map_step: move"]), questions),
            picks,
            fallbacks,
            {str(one["id"]): str(one["action"]) for one in moving},
            str(CONTRACT["map_step"]["new_place"]),
        )
        names = {location["id"]: location["name"] for location in locations}
        made: dict[str, str] = {}
        for mover_id, labels in picks.items():
            chosen = (answers.get(mover_id) or {}).get("choice") if isinstance(answers.get(mover_id), Mapping) else None
            if chosen is None or labels.get(str(chosen)) != NEW_PLACE:
                continue
            # The place named in the round, made once for every mover who goes there, inside what holds where they were.
            # The story's own lines only: a roll's stakes line is the table's (scen195, 2026-12-13: "Fennick's tools" in
            # a lock-picking stake made a place called "Fennick's").
            told = "\n".join(turn["content"] for turn in round_turns if turn["channel"] == "ic")
            known = [location["name"] for location in locations] + [one["name"] for one in persons]
            # A name in the mover's own line first (a place only mentioned elsewhere in the round is not where they
            # went), then one the round's story says, then the kind of place in the mover's own line alone (scen195:
            # "the quay" and "the warehouse" taken from the narration made two places no one went to).
            action = next((str(one["action"]) for one in moving if one["id"] == mover_id), "")
            found = (
                new_place_name(action, known, generic=False)
                or new_place_name(told, known, generic=False)
                or new_place_name(action, known)
            )
            place_id = made.get(found[0]) if found is not None else None
            if found is not None and place_id is None and wiki:
                here = next((one.get("location_id") for one in persons if one["id"] == mover_id), None)
                holder = next((one.get("parent_id") for one in locations if one["id"] == here), None)
                place = await ensure_location(self.model_registry, requester, wiki, found[0], found[1], holder)
                if place is not None:
                    place_id = made[found[0]] = str(place["id"])
                    names[place_id] = str(place.get("name") or found[0])
            # Unmade (no name in the round, or no ensure_location in the wiki): out to the place that holds where they
            # were, for they left (contract map_step.$unsure_moves); with nothing holding it, they stay.
            if place_id is None:
                here = next((one.get("location_id") for one in persons if one["id"] == mover_id), None)
                place_id = next((one.get("parent_id") for one in locations if one["id"] == here), None)
            picks[mover_id] = {**labels, str(chosen): place_id or ""}
        moves = []
        for move in tick_moves(answers, picks, fallbacks, persons):
            moved, landed = await move_person_to(
                self.model_registry, requester, str(move["person_id"]), str(move["to"]), "the story"
            )
            if not moved:
                continue
            moves.append({**move, "to_name": names.get(str(move["to"]), move["to"])})
            # The table follows the seat: the scene their token landed on becomes the campaign's current scene, so who
            # is present (and who joins a fight) is who is there (scen188, 2026-12-12: the seat walked to the Customs
            # House, the scene stayed the Leaning Lantern, and the whole common room joined a fight on the quay).
            if landed and str(move["person_id"]) == str(playing_id or "") and landed != scene_before:
                await activate_scene(self.model_registry, requester, landed)
        return await answer(moves, None)

    async def _end_later_fight(self, chat: Any, rows: Sequence[Any], leaf_id: str | None) -> bool:
        """The campaign's running fight ended when it began after the line at `leaf_id`; whether one was."""
        from zephyrex.extensions.AbstractExtensionProvider import loaded_ability

        line = next((one for one in rows if str(one.id) == leaf_id), None)
        current = loaded_ability(self.model_registry, "rpg_combat", "current_encounter")
        ending = loaded_ability(self.model_registry, "rpg_combat", "end_encounter")
        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        if line is None or current is None or ending is None or not wiki:
            return False
        requester = str(self.requester.id)
        try:
            going = await call_ability(current, requester, wiki)
        except HTTPException:
            return False
        if not isinstance(going, dict) or not going.get("id") or going.get("status") == "ended":
            return False
        if not began_after(going.get("created_at"), getattr(line, "created_at", None)):
            return False
        try:
            await call_ability(ending, requester, str(going["id"]))
        except HTTPException:
            return False
        return True

    @custom_route(
        method="POST",
        path="/rewind_place",
        input_model=RewindPlaceRequestEnvelope,
        output_model=RewindPlaceEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="A rewound campaign's party back where it was at the line the story goes on from",
    )
    async def rewind_place_route(self, body: RewindPlaceRequestEnvelope) -> RewindPlaceEnvelope:
        asked = body.rewind_place

        def answer(
            reason: str | None, found: Mapping[str, Any] | None = None, moved: list[str] | None = None
        ) -> RewindPlaceEnvelope:
            return RewindPlaceEnvelope(
                rewind_place=RewindPlace(
                    place=(found or {}).get("name"),
                    location_id=(found or {}).get("location_id"),
                    moved=moved or [],
                    reason=reason,
                )
            )

        chat = self._manager(ChatManager).get(id=asked.chat_id)
        rows = await asyncio.to_thread(self._manager(ChatMessageManager).list, chat_id=chat.id)
        # A fight begun after that moment belongs to the branch left behind (build91's suite, Down the Silverrun: the
        # first fork's fight still ran at the second fork, so its attack was a turn in the old fight and no new one
        # started): ended in the VTT, whatever the place.
        await self._end_later_fight(chat, rows, asked.leaf_id)
        banner = place_on_branch(rows, asked.leaf_id)
        if banner is None:
            return answer("no place on the branch")
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        requester = str(self.requester.id)
        playing_id, _marks = await asyncio.to_thread(play_context, requester, self.model_registry, chat.id)
        _assembled, _request, _sampler, _active, context = await asyncio.to_thread(
            self._inputs,
            GenerateRequest(chat_id=asked.chat_id, leaf_id=asked.leaf_id, mode="narrate"),
            save_timers=False,
        )
        world = [entity for entity in context["world"] if not entity.get("deleted")]
        locations = [
            {"id": entity["id"], "name": entity["name"], "aliases": list(entity.get("aliases") or [])}
            for entity in world
            if entity.get("kind") == "location"
        ]
        found = location_line(banner, locations)
        if found is None or found.get("location_id") is None:
            return answer("the place isn't one of the campaign's locations", found)
        where = {str(entity["id"]): entity.get("location_id") for entity in world if entity.get("kind") == "person"}
        party = list(
            dict.fromkeys([*([playing_id] if playing_id else []), *(str(one) for one in chat.character_ids or [])])
        )
        moved = [
            person
            for person in party
            if person in where
            and str(where[person] or "") != str(found["location_id"])
            and await move_person(self.model_registry, requester, person, str(found["location_id"]), "rewound")
        ]
        return answer(None, found, moved)

    @custom_route(
        method="POST",
        path="/develop_freeform",
        input_model=DevelopFreeformRequestEnvelope,
        output_model=DevelopedFreeformEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="The seat's freeform character filled in from what the story has established, nothing invented",
    )
    async def develop_freeform_route(self, body: DevelopFreeformRequestEnvelope) -> DevelopedFreeformEnvelope:
        def answer(
            reason: str, person_id: str | None = None, fields: list[str] | None = None
        ) -> DevelopedFreeformEnvelope:
            return DevelopedFreeformEnvelope(
                develop_freeform=DevelopedFreeform(
                    developed=bool(fields), person_id=person_id, fields=fields or [], reason=reason
                )
            )

        chat = self._manager(ChatManager).get(id=body.develop_freeform.chat_id)
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        requester = str(self.requester.id)
        playing_id, _marks = await asyncio.to_thread(play_context, requester, self.model_registry, chat.id)
        if playing_id is None:
            return answer("no seat")
        rows = self._manager(ChatMessageManager).list(chat_id=chat.id)
        if not rows:
            return answer("nothing in the story yet")
        _assembled, _request, sampler, _active, context = await asyncio.to_thread(
            self._inputs,
            GenerateRequest(chat_id=chat.id, leaf_id=str(rows[-1].id), mode="narrate"),
            save_timers=False,
            purpose="summary",
        )
        seat = next((entity for entity in context["world"] if str(entity.get("id")) == playing_id), None)
        if not is_freeform(seat):
            return answer("the seat's character isn't freeform", playing_id)
        story = set(PROMPT["story_channels"])
        lines = [
            str(turn["content"])
            for turn in context["history"]
            if turn["channel"] in story and not turn["x_carded"] and not turn["hidden"]
        ][-int(CONTRACT["freeform"]["window_lines"]) :]
        if not lines:
            return answer("nothing in the story yet", playing_id)
        name = str((seat or {}).get("name") or "")
        messages = [
            {"role": "system", "content": str(CONTRACT["freeform"]["prompt"]).replace("{{name}}", name)},
            {"role": "user", "content": "\n".join(lines)},
        ]
        try:
            fields = npc_writing(await self._ask(context, sampler, messages))
        except HTTPException:
            return answer("the model gave nothing", playing_id)
        kept = ("summary", "personality", "motive", "voice")
        filled = {"entry": npc_entry(fields), **{key: fields[key] for key in kept}}
        written = {key: value for key, value in filled.items() if value}
        if not written:
            return answer("the story hasn't shown them yet", playing_id)
        done = await update_person(self.model_registry, requester, playing_id, written)
        return answer("" if done is not None else "the wiki didn't take it", playing_id, list(written) if done else [])

    def _reformat_endpoint(self) -> Any:
        """The person's model for reformatting (contract reformat roles, in order), or None."""
        rows = sorted(self._manager(ModelEndpointManager).list(), key=lambda row: row.name)
        for role in REFORMAT["roles"]:
            serving = [row for row in rows if role in (row.roles or []) and (row.api or "chat") == "chat"]
            found = next((row for row in serving if row.is_default), None) or next(iter(serving), None)
            if found is not None:
                return found
        return None

    async def _reformat(
        self, context: dict[str, Any], prose: str, seat_name: str, leaf_id: str | None = None
    ) -> dict[str, Any]:
        """The narrator's prose as runs, attributed among the people present only ({runs, cut, reformatted});
        reformatted false (with why) when there's no model, no usable answer, or it rewrote the prose."""
        chat = context["chat"]
        story = set(PROMPT["story_channels"])
        story_turns = [
            turn
            for turn in context["history"]
            if turn["channel"] in story and not turn["x_carded"] and not turn["hidden"]
        ]
        tokens = await self._scene_tokens(chat)
        present = present_people(chat, context["playing_id"], context["world"], story_turns, tokens)
        # Nothing is credited to someone who isn't here (the operator, 2026-11-25, chat d219ba90: "why is the
        # captain speaking/acting. She's not fucking there"): on a VTT scene, a cast member without a token on it
        # is absent, and the narration about them stays narration.
        here = {str(one["id"]) for one in present}
        cast = [one for one in context["cast"] if tokens is None or str(one["id"]) in here]
        people = list({str(one["id"]): one for one in [*cast, *present]}.values())
        # Someone the prose shows by how they look is in view, token or not (the operator, 2026-11-25: Lord Bastian,
        # "a human heir to ashgrove manor" at the threshold, had his "he grips the doorframe" credited to Seraphine,
        # the only one listed it could go to). A name alone (a name on a document) still brings no one in.
        people += seen_by_description(prose, context.get("naming") or [], context["world"], people)
        if seat_name and context["playing_id"] is not None:
            people.append({"id": str(context["playing_id"]), "name": seat_name})
        names = [str(one["name"]) for one in people]
        # The decision model labels the parts when the person has one (the operator, 2026-12-04: "finish the d1 port
        # with RPG"; contract reformat.decide); else their reformat-role model does, as before.
        deciding = self._decider() is not None
        endpoint = None if deciding else self._reformat_endpoint()
        if not deciding and endpoint is None:
            return {"reformatted": False, "reason": "no reformat model", "runs": [], "cut": False}
        key = decrypt_secret(endpoint.api_key) if endpoint is not None and endpoint.api_key else ""
        traits = (
            traits_of({"model": endpoint.model, "traits": dict(getattr(endpoint, "traits", None) or {})})
            if endpoint is not None
            else {}
        )
        # The banner's place is the server's (on a scene change only): none is kept from the reply.
        prose = story_form(prose)
        # Who each present person is, in a line, so the formatter credits by pronoun and addressee.
        known = {
            str(entity["id"]): entity for entity in context["world"] if entity.get("kind") in ("person", "pc", "npc")
        }
        who = {
            # With their pronouns first (Pronouns.py), so "he" is never credited to her.
            str(one["name"]): with_pronouns(
                {**one, **(known.get(str(one["id"])) or {})},
                one_line(str((known.get(str(one["id"])) or {}).get("summary") or one.get("description") or "")),
            )
            for one in people
        }
        # Each with who they are, so a pronoun means someone it can (ActionLines.pronoun_of).
        # And how the party sees whom they don't know by name, so "The hooded woman (to ...)" is hers (Naming.py).
        described = described_people(
            [{**one, "summary": who.get(str(one["name"]), "")} for one in people], context.get("naming") or []
        )
        note = ""
        failed: list[str] = []
        result: dict[str, Any] = {}
        # The formatter's result checked by the decision model, and sent once more if it breaks a requirement
        # (the operator, 2026-11-24: "pass the result of the formatter to the decision model and ask if it meets
        # the format requirements").
        # The decision model's answer is the same each time it's asked: one pass. A labelling model can take a note.
        for attempt in (1,) if deciding else (1, 2):
            started = time.monotonic()
            content: str | None
            if deciding:
                parts = without_name_scraps(prose_parts(prose), names)
                # Each one the party knows only by sight with how they are seen (Reformat.label_questions' seen).
                shown = descriptions(context.get("naming") or [])
                state, label_asked = label_questions(
                    parts,
                    names,
                    seat_name if context["playing_id"] is not None else None,
                    {name: shown[name.lower()] for name in names if name.lower() in shown},
                )
                # A few parts per call, the calls side by side (Self Hosted AI, 2026-12-04: one call per reply made the
                # decision tier's p95 4.7 s and kept it on one GPU; split, they spread over both): each call reads the
                # whole prose and labels only its parts (contract reformat.decide.parts_per_call).
                answers: dict[str, Any] | None = {}
                if label_asked:
                    # The prose kept before any call goes out, so a reply whose labelling never finishes can still be
                    # read (run105, 2026-12-07: a reply that sent 484 calls was never saved, and nothing showed it).
                    self._reformat_snapshot(chat, leaf_id, endpoint, prose, names, who, note, None, attempt, 0.0)
                    per = max(1, int(REFORMAT["decide"].get("parts_per_call", 3)))
                    numbers = sorted({int(key.rsplit("_", 1)[1]) for key in label_asked})
                    groups = [numbers[at : at + per] for at in range(0, len(numbers), per)]
                    asked_for = SimpleNamespace(chat_id=str(chat.id), leaf_id=leaf_id)
                    got = await self._label_paced(asked_for, state, label_asked, groups)
                    answers = {}
                    for one in got:
                        if one is None:
                            answers = None
                            break
                        answers.update(one)
                # A quotation no one present says is someone the narration brought in: made a person and theirs.
                if answers:
                    count = len(people)
                    answers = await self._newcomers(chat, context, leaf_id, parts, answers, names, people)
                    if len(people) > count:
                        described = described_people(
                            [{**one, "summary": who.get(str(one["name"]), "")} for one in people],
                            context.get("naming") or [],
                        )
                # The answers with their probabilities beside the labels, for tuning the kind threshold (Self Hosted
                # AI, 2026-12-04: d1's errors are narration called "do").
                content = (
                    json.dumps({"labels": labels_from_answers(answers, parts, names), "answers": answers})
                    if answers is not None
                    else None
                )
            else:
                assert endpoint is not None
                body = {
                    **reformat_request(endpoint.model, prose, names, note, who),
                    **(
                        thinking_fields("off", traits.get("reasoning_effort")) if traits.get("reasoning_effort") else {}
                    ),
                }
                try:
                    async with httpx.AsyncClient(timeout=float(REFORMAT["timeout_seconds"])) as client:
                        answer = await client.post(
                            f"{endpoint.base_url.rstrip('/')}/chat/completions",
                            headers=with_extra_headers(
                                {
                                    "Content-Type": "application/json",
                                    **({"Authorization": f"Bearer {key}"} if key else {}),
                                },
                                getattr(endpoint, "extra_headers", None),
                            ),
                            json=with_extra_body(body, getattr(endpoint, "extra_body", None)),
                        )
                    content = answer.json()["choices"][0]["message"]["content"] if answer.status_code < 400 else None
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                    content = None
            items = reformat_items(story_text(content), names, prose) if isinstance(content, str) else None
            # Each reformat kept for review and for scoring formatter models against (Self Hosted AI, 2026-12-04: who
            # said what can't be judged from the saved lines, whose attribution is the formatter's): the raw prose,
            # who was present, each one's line, the answer and how long it took. A review record; never stops a turn.
            self._reformat_snapshot(
                chat, leaf_id, endpoint, prose, names, who, note, content, attempt, time.monotonic() - started
            )
            logger.info(
                f"reformat {'the decision model' if deciding else getattr(endpoint, 'model', '')} (try {attempt}): "
                f"{len(items or [])} items in "
                f"{time.monotonic() - started:.1f}s among {len(names)} present"
            )
            if items is None:
                return {"reformatted": False, "reason": "no usable answer", "runs": [], "cut": False}
            if not all(item.get("from_parts") for item in items) and not faithful(prose, items):
                return {"reformatted": False, "reason": "it rewrote the prose", "runs": [], "cut": False}
            # Held to the prose's own words: quoted speech is speech, and a line is whose the prose makes it
            # (build60's live run, 2026-11-24, chat d219ba90: Delphine Halloway's words saved as Bram Holloway's),
            # and aimed at whom the prose says, else at the seat, whose line the reply answers.
            items = grounded(items, prose, described, seat_name)
            # What it retells is kept and flagged, as in a structured turn (_save_structured; build96's Tavern Start:
            # the narrator re-telling Fennick's own lines and the opening's beats word for word).
            retold = retold_texts(
                items, as_seen(context, [str(turn["content"]) for turn in story_turns]), told_lines(context)
            )
            result = structured_runs(items, people, seat_name, "", context.get("seat_kept") or (), retold)
            # Every present person's action is their action line, present tense, by construction (the operator,
            # 2026-11-24: "HOW THE FUCK ARE WE STILL NOT TAGGING ACTIONS?"): what the formatter left as narration is
            # named for its second try, and moved in any case.
            found_flags = carried(result["runs"])
            normalised, wrong = action_lines(result["runs"], described)
            if normalised and found_flags:
                normalised[0] = {
                    **normalised[0],
                    "flags": merged(normalised[0].get("flags"), found_flags, seat=seat_name),
                }
            result = {**result, "runs": normalised}
            if wrong and attempt == 1:
                note = str(REFORMAT["action_note"]).replace("{{sentences}}", " | ".join(wrong))
                continue
            asked = SimpleNamespace(chat_id=str(chat.id), leaf_id=leaf_id)
            questions = check_questions(result["runs"], people)
            judged = await self._decide("format_check", asked, rendered_runs(result["runs"]), questions)
            failed = failed_checks(judged, result["runs"], people)
            if not failed:
                break
            note = str(REFORMAT["retry_note"]).replace("{{failed}}", " ".join(failed))
        return {"reformatted": True, "reason": "", "format_failed": failed, **result}

    async def _newcomers(
        self,
        chat: Any,
        context: Mapping[str, Any],
        leaf_id: str | None,
        parts: Sequence[Mapping[str, Any]],
        answers: dict[str, Any],
        names: list[str],
        people: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """The labels' answers with each quotation given to someone not listed made the newcomer's who says it (the
        operator, 2026-12-11: "Failed to make a new character and give them dialog"; the narrator's barkeep "looks up as
        you enter ... 'Evening. What'll it be?'" was left in the narrator's line). The figures its paragraph brings in
        (speaking_figures) are put to the decision model; a sure pick is made a person of the campaign (the wiki's
        ensure_person, the same one if the name is there), joins the cast, is put on the scene beside the seat, and is
        added to ``people`` and ``names`` so the labels credit them."""
        unlisted = str(REFORMAT["unlisted"])
        # A quotation given to no one is someone's too (scen183, 2026-12-11: the thin dice man's credited line was
        # labelled "no one" and saved as the narrator's).
        unsaid = {unlisted, str(REFORMAT["decide"]["no_one"]), None}
        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        asked_of = [at for at, part in enumerate(parts, start=1) if part["quoted"]]

        def tag_of(at: int) -> Mapping[str, Any] | None:
            """The speech tag just before the quotation numbered ``at``, in its paragraph ("The barrel-armed landlady
            (to Fennick Quill):"), or None."""
            tag = parts[at - 2] if at >= 2 else None
            if tag is None or tag["quoted"] or tag["paragraph"] != parts[at - 1]["paragraph"]:
                return None
            if credited_speaker(str(tag["text"]), []) != (None, None):
                return tag
            # No tag, but an action beat before it in its paragraph ("The woman in grey leans back. "The Customs House
            # has three doors..."", scen185, 2026-12-12, saved as the narrator's): the beat's subject is the speaker.
            beats: list[str] = []
            for one in reversed(parts[: at - 1]):
                if one["quoted"] or one["paragraph"] != parts[at - 1]["paragraph"]:
                    break
                beats.append(str(one["text"]))
            made_tag = beat_tag(beats)
            if made_tag is None or credited_speaker(made_tag, []) == (None, None):
                return None
            return {**tag, "text": made_tag, "beat": True}

        tagged = {at for at in asked_of if tag_of(at) is not None}
        if wiki is None or (
            not tagged and all((answers.get(f"speaker_{at}") or {}).get("choice") not in unsaid for at in asked_of)
        ):
            return answers
        world = context["world"]
        places = [
            str(entity["name"])
            for entity in world
            if entity.get("kind") == "location" and not entity.get("deleted") and entity.get("name")
        ]
        known: list[dict[str, Any]] = [
            *people,
            *(
                {"id": entity["id"], "name": entity["name"], "unnamed_as": entity.get("unnamed_as")}
                for entity in world
                if entity.get("kind") == "person" and not entity.get("deleted") and not entity.get("canon")
            ),
        ]
        asked = SimpleNamespace(chat_id=str(chat.id), leaf_id=leaf_id)
        requester = str(self.requester.id)
        chats = self._manager(ChatManager)
        made: dict[str, str] = {}
        answers = dict(answers)

        async def newcomer(figure: Mapping[str, str], part: Mapping[str, Any]) -> str | None:
            """The figure made a person of the campaign (the same one if the name is there), in the cast and on the
            scene beside the seat, and added to those the labels may credit: their name, or None if refused."""
            description = " ".join(
                str(one["text"]) for one in parts if one["paragraph"] == part["paragraph"] and not one["quoted"]
            )
            person = await ensure_person(self.model_registry, requester, wiki, figure["name"], description)
            if person is None:
                return None
            person_id, name = str(person["id"]), str(person.get("name") or figure["name"])
            cast = list(chats.get(id=chat.id).character_ids or [])
            if person_id not in cast:
                chats.update(chat.id, character_ids=[*cast, person_id])
            await place_in_scene(self.model_registry, requester, wiki, person_id, context.get("playing_id"))
            people.append({"id": person_id, "name": name})
            known.append({"id": person_id, "name": name})
            if name not in names:
                names.append(name)
            made[figure["role"]] = name
            return name

        for at, part in enumerate(parts, start=1):
            if not part["quoted"]:
                continue
            # A tag naming who says it ("The thin dice man (to Fennick Quill):") settles it, whatever the model answered
            # (scen184, 2026-12-12: "The barrel-armed landlady (to Fennick Quill): ..." was given to Fennick Quill, the
            # seat, at 0.50, and saved as the narrator's): the person it names, by name or by how the party sees them,
            # else the figure it describes made someone new.
            tag = tag_of(at)
            said_by = (answers.get(f"speaker_{at}") or {}).get("choice")
            # A beat only settles a quotation the model gave to no one: a tag after it ('"Get out," Mags says.') may
            # name another.
            if (tag is None or tag.get("beat")) and said_by not in unsaid:
                continue
            if tag is not None:
                person, described = credited_speaker(str(tag["text"]), known)
                if person is not None:
                    name = str(person["name"])
                    if all(str(one["id"]) != str(person["id"]) for one in people):
                        people.append({"id": str(person["id"]), "name": name})
                    if name not in names:
                        names.append(name)
                    answers[f"speaker_{at}"] = {"choice": name, "probability": 1.0}
                    continue
                if described is not None and not tag.get("beat"):
                    credited = made.get(described["role"]) or await newcomer(described, part)
                    if credited is not None:
                        answers[f"speaker_{at}"] = {"choice": credited, "probability": 1.0}
                    continue
            # A beat describing someone new ("The woman in grey leans back.") is asked like someone not listed: the
            # beat says who acts, not that they speak ("The door creaks. "Who's there?"" makes no one of the door).
            beat = tag is not None and bool(tag.get("beat"))
            if not beat and (answers.get(f"speaker_{at}") or {}).get("choice") != unlisted:
                continue
            figures = speaking_figures(parts, at - 1, known, places)
            again = next((made[one["role"]] for one in figures if one["role"] in made), None)
            if again is not None:
                answers[f"speaker_{at}"] = {"choice": again, "probability": 1.0}
                continue
            if not figures:
                continue
            passage = " ".join(str(one["text"]) for one in parts if one["paragraph"] == part["paragraph"])
            question = {
                "type": "choice",
                "instructions": str(NPC_AUTHOR["speaker_question"])
                .replace("{{quote}}", str(part["text"]))
                .replace("{{known}}", str(NPC_AUTHOR["known"]))
                .replace("{{none}}", str(NPC_AUTHOR["none"])),
                "criteria": [one["phrase"] for one in figures] + [str(NPC_AUTHOR["known"]), str(NPC_AUTHOR["none"])],
            }
            state = str(NPC_AUTHOR["known_list"]).replace("{{people}}", known_people(known)) + "\n\n" + passage
            got = await self._decide("Reformat: newcomer", asked, state, {"npc": question})
            chosen = (got or {}).get("npc") or {}
            figure = next((one for one in figures if one["phrase"] == chosen.get("choice")), None)
            # Making a person is a large action: only on a confident pick (contract decide_certainty npc_needed).
            if figure is None or not certain(chosen, "npc_needed"):
                continue
            authored = await newcomer(figure, part)
            if authored is not None:
                answers[f"speaker_{at}"] = {"choice": authored, "probability": chosen.get("probability")}
        return answers

    async def _scene_moves(
        self,
        asked: Any,
        chat: Any,
        scene: Mapping[str, Any] | None,
        round_turns: Sequence[Mapping[str, Any]],
        world: Sequence[Mapping[str, Any]],
        seat: str | None,
        just_moved: frozenset[str] | set[str] = frozenset(),
    ) -> list[dict[str, Any]]:
        """The scene moves a round's lines make (MapStep.scene_questions): each person they name, asked
        whether they left or arrived, the VTT's tokens moved to match. No scene, or no one named, nothing. Whoever
        ``just_moved`` names (the round's movers, already placed) is left as the movers step put them."""
        if scene is None:
            return []
        text = scene_text(round_turns)
        people = [
            {
                "id": str(entity["id"]),
                "name": str(entity["name"]),
                "aliases": list(entity.get("aliases") or []),
                "person_kind": str(entity.get("person_kind") or ""),
            }
            for entity in world
            if entity.get("kind") == "person"
            and not entity.get("deleted")
            and not entity.get("canon")
            and str(entity["id"]) not in just_moved
        ]
        on_scene = await self._scene_tokens(chat) or []
        questions = scene_questions(text, people, on_scene, seat)

        # Whether someone has arrived is asked once per person and scene (the operator, 2026-12-08: "Why are you
        # running arrival decisions on people already present?"; the Missing Merchant's parlour talk, every person in it
        # off the VTT's stale docks scene, asked "has arrived" every round and never placed). A placement that didn't
        # take isn't asked again on that scene; a person who left it and is named again is.
        def arrival(key: str) -> str:
            return f"{chat.id}:{scene['id']}:{key.removeprefix('scene_')}"

        # Whoever speaks or acts in the round is in the scene (the operator, 2026-12-08, the Missing Merchant: Delphine
        # and Mira talking in the parlour, their tokens elsewhere, asked "has arrived" every round): put on it, never
        # asked; once per scene, as an asked arrival is.
        ids = {str(one["id"]) for one in people}
        speaking = (
            {
                str(turn.get("speaker_character_id"))
                for turn in round_turns
                if turn.get("role") == "character" and str(turn.get("speaker_character_id")) in ids
            }
            - set(on_scene)
            - {seat or ""}
        )
        requester = str(self.requester.id)
        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        names = {one["id"]: one["name"] for one in people}
        moved: list[dict[str, Any]] = []
        for person_id in sorted(speaking):
            questions.pop(f"scene_{person_id}", None)
            if ARRIVALS_ASKED.get(arrival(f"scene_{person_id}")):
                continue
            ARRIVALS_ASKED.set(arrival(f"scene_{person_id}"), True)
            applied = await place_in_scene(self.model_registry, requester, wiki, person_id, seat) is not None
            moved.append(
                {"person_id": person_id, "change": "arrived", "name": names.get(person_id, ""), "applied": applied}
            )
        arriving = [key for key in questions if key.removeprefix("scene_") not in set(on_scene)]
        for key in arriving:
            if ARRIVALS_ASKED.get(arrival(key)):
                del questions[key]
        if not questions:
            if moved:
                forget_turns()
            return moved
        for key in arriving:
            if key in questions:
                ARRIVALS_ASKED.set(arrival(key), True)
        answers = await self._decide("map_step: scene", asked, text, questions)
        remove = loaded_ability(self.model_registry, "rpg_scene", "remove_person_from_scene")
        changes = scene_changes(answers, questions)
        # A departure the lines state outright is applied even when the decision model missed it (MapStep.departures).
        said_left = {change["person_id"] for change in changes if change["change"] == "left"}
        changes += [
            {"person_id": pid, "change": "left"}
            for pid in departures(text, people, on_scene, seat)
            if pid not in said_left and f"scene_{pid}" in questions
        ]
        for change in changes:
            person_id = change["person_id"]
            applied = False
            if change["change"] == "arrived":
                # Putting someone on the scene is a large action (contract decide_certainty "map_step: arrive"):
                # build96's Tavern Start put Magistrate Aldous in the Lantern on "you're up before Magistrate Aldous
                # come morning", and he fought in the brawl.
                if not certain((answers or {}).get(f"scene_{person_id}"), "map_step: arrive"):
                    continue
                applied = await place_in_scene(self.model_registry, requester, wiki, person_id, seat) is not None
            elif remove is not None:
                try:
                    done = await call_ability(remove, requester, str(scene["id"]), person_id)
                    applied = bool(done.get("removed")) if isinstance(done, dict) else False
                except HTTPException:
                    applied = False
                if applied:
                    ARRIVALS_ASKED.set(f"{chat.id}:{scene['id']}:{person_id}", False)
            moved.append({**change, "name": names.get(person_id, ""), "applied": applied})
        if moved:
            forget_turns()
        return moved

    async def _scene_tokens(self, chat: Any) -> list[str] | None:
        """The persons on the chat's current VTT scene (presence from the VTT), or None without one."""
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        requester = str(self.requester.id)
        # Only where the seat is: a scene they left says nothing of who is with them (WikiReads.seat_away).
        seat, _marks = await asyncio.to_thread(play_context, requester, self.model_registry, chat.id)
        people: list[str] | None = await scene_people(
            self.model_registry, requester, wiki, str(seat) if seat is not None else None
        )
        return people

    async def _battlemap(self, chat_id: str, force: bool = False) -> BattlemapDrawn:
        """The chat's current scene drawn as a top-down battlemap by the owner's image-role model, kept as
        an asset and set as the scene's map (the VTT's current_scene and set_scene_background)."""
        from zephyrex.extensions.ai_chat.Battlemap import (  # type: ignore[import-not-found]
            asset_link,
            battlemap_prompt,
            mark_drawn,
            needs_battlemap,
        )

        chat = self._manager(ChatManager).get(id=chat_id)
        requester = str(self.requester.id)
        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        scene = await scene_now(self.model_registry, requester, wiki)
        if scene is None:
            return BattlemapDrawn(reason="no scene")
        scene_id = str(scene["id"])
        if not needs_battlemap(scene, force):
            return BattlemapDrawn(scene_id=scene_id, reason="the scene has a picture")
        if self._drawing_endpoint() is None:
            return BattlemapDrawn(scene_id=scene_id, reason="no image model")
        mark_drawn(scene_id)
        location_id = scene.get("location_id")
        place = (
            next(
                iter(await asyncio.to_thread(world_entities_by_id, self.model_registry, requester, [str(location_id)])),
                None,
            )
            if location_id
            else None
        )
        name = str((place or {}).get("name") or scene.get("name") or "")
        image = await self._draw(battlemap_prompt(name, str((place or {}).get("summary") or "")))
        asset_id = await store_picture(self.model_registry, requester, f"{name or 'Scene'} battlemap", image)
        if asset_id is None:
            return BattlemapDrawn(scene_id=scene_id, reason="no asset store")
        link = asset_link(asset_id)
        if not await set_scene_background(self.model_registry, requester, scene_id, link):
            return BattlemapDrawn(scene_id=scene_id, reason="the VTT can't set a scene's map")
        logger.info(f"battlemap for scene {scene_id} ({name}): {link}")
        return BattlemapDrawn(scene_id=scene_id, background_url=link)

    async def _battlemap_quietly(self, chat_id: str) -> None:
        """A turn's battlemap in the background: nothing it meets stops or slows the turn."""
        try:
            await self._battlemap(chat_id)
        except Exception as error:  # a battlemap is extra: the turn goes on without it
            logger.info(f"no battlemap for chat {chat_id}: {error}")

    @custom_route(
        method="POST",
        path="/battlemap",
        input_model=BattlemapRequestEnvelope,
        output_model=BattlemapDrawnEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="The chat's current scene drawn again as a top-down battlemap (the GM's Regenerate map)",
    )
    async def battlemap_route(self, body: BattlemapRequestEnvelope) -> BattlemapDrawnEnvelope:
        return BattlemapDrawnEnvelope(battlemap=await self._battlemap(body.battlemap.chat_id, force=True))

    @custom_route(
        method="GET",
        path="/campaign_mode",
        output_model=CampaignModeEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="A campaign's resolution mode (narrative, mechanical, hybrid), or none: the freeform gate",
    )
    async def campaign_mode_route(self, campaign_id: str) -> CampaignModeEnvelope:
        frame = frame_for(self._manager(CampaignFrameManager), campaign_id)
        return CampaignModeEnvelope(
            campaign_mode=CampaignMode(campaign_id=campaign_id, resolution_mode=getattr(frame, "resolution_mode", None))
        )

    @custom_route(
        method="POST",
        path="/label_lines",
        input_model=LabelLinesRequestEnvelope,
        output_model=LabelLinesEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Each line of a saved story message labelled by the decision model: kind, actor, target, icon",
    )
    async def label_lines_route(self, body: LabelLinesRequestEnvelope) -> LabelLinesEnvelope:
        asked = body.label_lines
        chat = self._manager(ChatManager).get(id=asked.chat_id)
        messages = self._manager(ChatMessageManager)
        message = messages.get(id=asked.message_id)
        if message.chat_id != chat.id:
            raise HTTPException(
                status_code=422,
                detail={"message": "The message must be in the chat", "code": "validation_error"},
            )
        swipes = list(message.swipes or [])
        text = swipes[message.swipe_index] if 0 <= message.swipe_index < len(swipes) else ""
        lines = message_lines(str(text))
        if not lines:
            return LabelLinesEnvelope(label_lines={"labels": []})
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        playing_id, _marks = await asyncio.to_thread(play_context, str(self.requester.id), self.model_registry, chat.id)
        _assembled, _request, _sampler, _active, context = await asyncio.to_thread(
            self._inputs, GenerateRequest(chat_id=asked.chat_id, leaf_id=message.id, mode="narrate"), save_timers=False
        )
        story = set(PROMPT["story_channels"])
        story_turns = [
            turn
            for turn in context["history"]
            if turn["channel"] in story and not turn["x_carded"] and not turn["hidden"]
        ]
        previous = [str(turn["content"]) for turn in story_turns[:-1]][-2:]
        persona = context["persona"]
        seat = [{"id": playing_id, "name": persona["name"]}] if persona is not None and playing_id is not None else []
        people: list[dict[str, str]] = []
        tokens = await self._scene_tokens(chat)
        # Each offered as the story shows them: a stranger by their description, the way the narration names them
        # (the operator's play, 2026-11-26: "the half-orc dockhand" never matched "Brannoc Two-Fists", and his lines
        # went to Brakka and Fennick). The id is the person's either way.
        from zephyrex.extensions.ai_chat.Naming import caption, descriptions

        seen_as = descriptions(context.get("naming") or [])
        for one in [*context["cast"], *seat, *present_people(chat, playing_id, context["world"], story_turns, tokens)]:
            if all(other["id"] != str(one["id"]) for other in people):
                name = str(one["name"])
                described = seen_as.get(name.strip().lower())
                people.append({"id": str(one["id"]), "name": caption(described) if described else name})
        # Labels already kept for these very lines are the answer: asked once per saved turn, never again on
        # a reload or a repeat call (Self Hosted AI, 2026-11-23: label calls were most of 44-64 a minute).
        kept = list(message.line_labels or [])
        if kept and [one.get("text") for one in kept] == [one["text"] for one in read_labels(lines, None, people)]:
            return LabelLinesEnvelope(label_lines={"labels": [held(one, people) for one in kept]})
        deciding = self._decider()
        answers = None
        if deciding is not None:
            # In small calls, at most two at once (Self Hosted AI, 2026-11-24: one call of ~48 questions outran
            # the 970's 120 s deadline and was cancelled whole); the answers merge by the line's place.
            gate = asyncio.Semaphore(2)

            async def one(state: str, questions: dict[str, dict[str, Any]]) -> Any:
                async with gate:
                    return await self._decide("label_lines", asked, state, questions)

            parts = await asyncio.gather(*(one(state, qs) for state, qs in label_chunks(lines, previous, people)))
            merged = {key: value for part in parts if isinstance(part, Mapping) for key, value in part.items()}
            answers = merged or None
        labels = read_labels(lines, answers, people)
        if answers is not None:
            # Kept with the line, so a reload shows them without another call.
            messages.update_trusted(message.id, line_labels=labels)
        return LabelLinesEnvelope(label_lines={"labels": labels})

    @custom_route(
        method="POST",
        path="/speech_options",
        input_model=SpeechOptionsRequestEnvelope,
        output_model=SpeechOptionsEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="How a speaker may speak here and to whom: the voice to those present, and their sheet's manners",
    )
    async def speech_options_route(self, body: SpeechOptionsRequestEnvelope) -> SpeechOptionsEnvelope:
        asked = body.speech_options
        chat = self._manager(ChatManager).get(id=asked.chat_id)
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        playing_id, _marks = await asyncio.to_thread(play_context, str(self.requester.id), self.model_registry, chat.id)
        requester = str(self.requester.id)
        # Light (Zephyrex RPG, 2026-11-22: the client asks on every leaf change and focus): no prompt is
        # built; the chat's latest branch and the turn's world (persons_for_turn), and the answer kept a turn.
        rows = self._manager(ChatMessageManager).list(chat_id=chat.id)
        leaf = rows[-1] if rows else None  # the list comes oldest first
        branch = branch_to(rows, str(leaf.id)) if leaf is not None else []
        turn = turn_start(rows, str(leaf.id), playing_id) if leaf is not None else None
        cached = _SPEECH.get((requester, chat.id, asked.speaker_id))
        if turn is not None and cached is not None and cached[0] == turn:
            return SpeechOptionsEnvelope(speech_options=cached[1])
        story = set(PROMPT["story_channels"])
        story_turns = [
            {
                "role": row.role,
                "speaker_character_id": row.speaker_character_id,
                "content": shown_text(row),
                "channel": row.channel,
            }
            for row in branch
            if row.channel in story and not row.x_carded and not row.hidden
        ]
        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        wanted = [*(chat.character_ids or []), *([playing_id] if playing_id is not None else [])]
        world = await asyncio.to_thread(persons_for_turn, self.model_registry, requester, chat.id, turn, wiki, wanted)
        tokens = await self._scene_tokens(chat)
        present = [
            one for one in present_people(chat, playing_id, world, story_turns, tokens) if one["id"] != asked.speaker_id
        ]

        def holder(entity: Mapping[str, Any], sheet: Mapping[str, Any] | None) -> dict[str, Any]:
            return {
                "id": str(entity["id"]),
                "name": str(entity["name"]),
                "gear": [str(item.get("name") or "") for item in (sheet or {}).get("gear") or []],
                # Known spells (the VTT's traits of kind "spell": 5e's Message, Sending).
                "abilities": [
                    str(one.get("name") or "")
                    for one in (sheet or {}).get("abilities") or []
                    if one.get("kind") == "spell"
                ],
                "location_id": entity.get("location_id"),
            }

        persons = [
            entity
            for entity in world
            if entity.get("kind") == "person" and not entity.get("deleted") and not entity.get("canon")
        ]
        found = next((entity for entity in persons if entity["id"] == asked.speaker_id), None)
        speaking = found or {"id": asked.speaker_id, "name": ""}
        # The speaker's sheet says what they carry and know; nothing on it, no manner beyond the voice.
        sheet = await character_sheet(self.model_registry, requester, asked.speaker_id)
        system = str(sheet["system"]) if sheet and sheet.get("system") else None
        parents = {str(entity["id"]): entity.get("parent_id") for entity in world if entity.get("kind") == "location"}
        known = [holder(entity, None) for entity in persons]
        options = speech_manners(system, holder(speaking, sheet), present, known, parents)
        if any(manner["id"] == "vox" for manner in options["manners"]):
            # Vox reaches those who carry one too: their sheets, read only when the speaker has one.
            limit = int(LIMITS["characters_per_chat"])
            others = [entity for entity in persons if entity["id"] != asked.speaker_id][:limit]
            sheets = [await character_sheet(self.model_registry, requester, str(entity["id"])) for entity in others]
            known = [holder(entity, read) for entity, read in zip(others, sheets, strict=True)]
            options = speech_manners(system, holder(speaking, sheet), present, known, parents)
        if turn is not None:
            _SPEECH[(requester, chat.id, asked.speaker_id)] = (turn, options)
        return SpeechOptionsEnvelope(speech_options=options)

    @custom_route(
        method="POST",
        path="/npc_needed",
        input_model=NpcNeededRequestEnvelope,
        output_model=NpcNeededEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Whether the person's latest line meets someone who isn't a person yet, to author first",
    )
    async def npc_needed_route(self, body: NpcNeededRequestEnvelope) -> NpcNeededEnvelope:
        def answer(needed: bool, reason: str, figure: Mapping[str, str] | None = None) -> NpcNeededEnvelope:
            return NpcNeededEnvelope(
                npc_needed=NpcNeeded(
                    needed=needed,
                    name=figure["name"] if figure else None,
                    role=figure["role"] if figure else None,
                    reason=reason,
                )
            )

        asked = body.npc_needed
        chat = self._manager(ChatManager).get(id=asked.chat_id)
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        playing_id, _marks = await asyncio.to_thread(play_context, str(self.requester.id), self.model_registry, chat.id)
        _assembled, _request, _sampler, _active, context = await asyncio.to_thread(
            self._inputs,
            GenerateRequest(chat_id=asked.chat_id, leaf_id=asked.leaf_id, mode="narrate"),
            save_timers=False,
        )
        story = set(PROMPT["story_channels"])
        story_turns = [
            turn
            for turn in context["history"]
            if turn["channel"] in story and not turn["x_carded"] and not turn["hidden"]
        ]
        latest = next((turn for turn in reversed(story_turns) if by_person(turn, playing_id)), None)
        if playing_id is None:
            # The GM's seat (live run, 2026-11-24: "a bloated drowned thing heaves itself out of the water at Tam" in
            # the GM's own line authored no one, so the fight had no foe): the line asked about (the branch ends at
            # it) is theirs.
            latest = story_turns[-1] if story_turns else latest
        if latest is None:
            return answer(False, "no line of the person's")
        persona = context["persona"]
        actor = persona["name"] if persona is not None else DEFAULT_USER_NAME
        known = [
            *context["cast"],
            *([{"id": playing_id, "name": actor}] if playing_id is not None else []),
            # The campaign's people, not a setting's canon (an SRD "Guard" is not the gate's guard).
            *(
                {"id": entity["id"], "name": entity["name"], "unnamed_as": entity.get("unnamed_as")}
                for entity in context["world"]
                if entity.get("kind") == "person" and not entity.get("deleted") and not entity.get("canon")
            ),
        ]
        # Free: a line that meets no one new asks no model.
        places = [
            str(entity["name"])
            for entity in context["world"]
            if entity.get("kind") == "location" and not entity.get("deleted") and entity.get("name")
        ]
        figures = npc_figures(str(latest["content"]), known, places)
        if not figures:
            return answer(False, "everyone the line meets is known")
        deciding = self._decider()
        if deciding is None:
            return answer(False, "no decision model")
        present = ", ".join(str(one["name"]) for one in context["cast"]) or "no one"
        # Everyone already in the story, by name and as they're described unnamed, so a figure who is one of them under
        # another name is told apart from someone new (the operator, 2026-11-26: "The new npc check needs a 'another
        # name for an existing character' option, with a character list injection in the context").
        question = {
            "type": "choice",
            "instructions": str(NPC_AUTHOR["question"])
            .replace("{{actor}}", actor)
            .replace("{{present}}", present)
            .replace("{{known}}", str(NPC_AUTHOR["known"])),
            "criteria": [figure["phrase"] for figure in figures] + [str(NPC_AUTHOR["known"]), str(NPC_AUTHOR["none"])],
        }
        scene = "\n".join(str(turn["content"]) for turn in story_turns[-6:])
        answers = await self._decide(
            "npc_needed",
            asked,
            str(NPC_AUTHOR["known_list"]).replace("{{people}}", known_people(known)) + "\n\n" + scene,
            {"npc": question},
        )
        chosen = (answers or {}).get("npc") or {}
        picked = chosen.get("choice")
        if picked == NPC_AUTHOR["known"]:
            return answer(False, "another name for someone already in the story")
        figure = next((one for one in figures if one["phrase"] == picked), None)
        if figure is None:
            return answer(False, "the decision model chose no one new")
        # Authoring a person is a large action: only on a confident pick (contract decide_certainty).
        if not certain(chosen, "npc_needed"):
            return answer(False, f"not sure enough of {figure['phrase']} ({chosen.get('probability')}): no one new")
        matched = await self._npc_match(asked, chat, context, story_turns, latest, figure, playing_id)
        if matched is not None:
            return NpcNeededEnvelope(
                npc_needed=NpcNeeded(
                    needed=False,
                    name=figure["name"],
                    role=figure["role"],
                    reason=f"{figure['phrase']} is {matched['name']}, already a person of the campaign",
                    matched_id=str(matched["id"]),
                    matched_name=str(matched["name"]),
                )
            )
        return answer(True, f"{actor}'s line meets {figure['phrase']}", figure)

    async def _npc_option(
        self, asked: Any, campaign_id: str | None, name: str, role: str, description: str
    ) -> str | None:
        """Which of the campaign's pack options (stat blocks; level, class and subclass where the pack has
        them) a new NPC is, picked by the decision model among the VTT's own list; None to leave it to the
        VTT's closest match."""
        options = await npc_sheet_options(self.model_registry, str(self.requester.id), campaign_id)
        if not options:
            return None
        labels: dict[str, str] = {}
        for option in options:
            parts = [str(option.get(key)) for key in ("class", "subclass") if option.get(key)]
            label = " ".join([str(option["name"]), *(f"({part})" for part in parts)])
            labels[label] = str(option["id"])
        question = {
            "type": "choice",
            "instructions": str(NPC_AUTHOR["sheet_question"])
            .replace("{{name}}", name)
            .replace("{{role}}", role)
            .replace("{{description}}", description.strip()),
            "criteria": {
                label: str(next(one for one in options if str(one["id"]) == option_id).get("summary") or "")[:200]
                for label, option_id in labels.items()
            },
        }
        answers = await self._decide("npc_sheet", asked, f"{name} ({role}): {description.strip()}", {"sheet": question})
        chosen = ((answers or {}).get("sheet") or {}).get("choice")
        return labels.get(str(chosen)) if chosen else None

    async def _npc_match(
        self,
        asked: Any,
        chat: Any,
        context: Mapping[str, Any],
        story_turns: Sequence[Mapping[str, Any]],
        latest: Mapping[str, Any],
        figure: Mapping[str, str],
        playing_id: str | None,
    ) -> Mapping[str, Any] | None:
        """The campaign's existing person a newly met figure is (the operator, 2026-11-23: "an NPC the opening
        names (the hooded woman at the tavern) is a person of the scenario, never authored again"): the
        people not yet met in the story, put to the decision model by their descriptions, or someone new
        (None). A match joins the chat's cast and stands beside the seat on the map, so lines credit them."""
        told = " ".join(str(turn["content"]) for turn in story_turns).lower()
        met = {str(one["id"]) for one in context["cast"]} | ({str(playing_id)} if playing_id else set())
        unmet = [
            entity
            for entity in context["world"]
            if entity.get("kind") == "person"
            and not entity.get("deleted")
            and not entity.get("canon")
            and str(entity["id"]) not in met
            and str(entity["name"]).lower() not in told
        ]
        if not unmet:
            return None
        limit = int(NPC_AUTHOR["match_characters"])
        someone_new = str(NPC_AUTHOR["someone_new"])
        described = {
            str(entity["name"]): " ".join(
                str(entity.get(key) or "").strip() for key in ("summary", "description") if entity.get(key)
            )[:limit]
            for entity in unmet
        }
        question = {
            "type": "choice",
            "instructions": str(NPC_AUTHOR["match_question"])
            .replace("{{phrase}}", figure["phrase"])
            .replace("{{someone_new}}", someone_new),
            "criteria": {**described, someone_new: ""},
        }
        found = await self._decide("npc_match", asked, str(latest["content"]), {"who": question})
        chosen = ((found or {}).get("who") or {}).get("choice")
        person: Mapping[str, Any] | None = next((entity for entity in unmet if str(entity["name"]) == chosen), None)
        if person is None:
            return None
        cast = list(chat.character_ids or [])
        if str(person["id"]) not in cast:
            self._manager(ChatManager).update(chat.id, character_ids=[*cast, str(person["id"])])
        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        await place_in_scene(self.model_registry, str(self.requester.id), wiki, str(person["id"]), playing_id)
        return person

    @custom_route(
        method="POST",
        path="/author_npc",
        input_model=AuthorNpcRequestEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        response_class=StreamingResponse,
        openapi_tags=("AI Chat",),
        summary="Author a new NPC the story needs: written, made a person of the campaign, a sheet, a portrait",
    )
    async def author_npc_route(self, body: AuthorNpcRequestEnvelope) -> StreamingResponse:
        asked = body.author_npc
        chats = self._manager(ChatManager)
        chat = chats.get(id=asked.chat_id)
        name, role = asked.name.strip(), asked.role.strip() or asked.name.strip()
        drawing = self._drawing_endpoint() is not None
        total = 4 if drawing else 3
        steps = NPC_AUTHOR["steps"]

        def step(index: int, label: str) -> str:
            return frame("step", {"label": label, "done": index, "total": total})

        async def authored() -> AsyncIterator[str]:
            requester = str(self.requester.id)
            yield step(0, str(steps["write"]).replace("{{name}}", name))
            # 1. Written by the summary model from the campaign's framing and the scene.
            _assembled, _request, sampler, _active, context = await asyncio.to_thread(
                self._inputs,
                GenerateRequest(chat_id=asked.chat_id, leaf_id=asked.leaf_id, mode="narrate"),
                False,
                "summary",
            )
            story = set(PROMPT["story_channels"])
            scene = "\n".join(
                str(turn["content"]) for turn in context["history"] if turn["channel"] in story and not turn["hidden"]
            )[-4000:]
            framed = frame_text(self._frame_of(chat.campaign_id))
            instruction = str(NPC_AUTHOR["author_prompt"]).replace("{{name}}", name).replace("{{role}}", role)
            messages = [
                {"role": "system", "content": "\n\n".join(part for part in (framed, instruction) if part)},
                {"role": "user", "content": scene or "(The story begins.)"},
            ]
            try:
                fields = npc_writing(await self._ask(context, sampler, messages))
            except HTTPException:
                fields = npc_writing("")
            summary = fields["summary"] or role
            yield step(1, str(steps["person"]))
            # 2. A GM-only person of the campaign, joined to the chat's cast.
            wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
            person = await ensure_person(self.model_registry, requester, wiki, name, summary) if wiki else None
            if person is None:
                yield frame("error", {"detail": "The wiki can't make this person here"})
                return
            person_id = str(person["id"])
            cast = list(chats.get(id=chat.id).character_ids or [])
            if person_id not in cast:
                chats.update(chat.id, character_ids=[*cast, person_id])
            filled = {"summary": summary, "entry": npc_entry(fields)}
            filled |= {key: fields[key] for key in ("personality", "motive", "voice") if fields[key]}
            await update_person(self.model_registry, requester, person_id, {k: v for k, v in filled.items() if v})
            # How the party sees them before they learn the name, and their gender (the operator, 2026-12-01: an
            # authored barkeep talked as "A stranger"): their own call, so a wiki that can't fill them yet refuses
            # only these.
            seen = {key: fields[key] for key in ("unnamed_as", "gender") if fields[key]}
            if seen:
                try:
                    await update_person(self.model_registry, requester, person_id, seen)
                except HTTPException:
                    pass
            yield step(2, str(steps["sheet"]))
            # 3. Their sheet from the VTT's compendium for the campaign's system: never a model's numbers. The
            # decision model picks which of the pack's options they are (the operator, 2026-11-23: "is a new
            # NPC needed, of what level, class and subclass"); without one, the VTT's closest match.
            option_id = await self._npc_option(asked, wiki, name, role, fields["description"] or summary)
            await npc_sheet(self.model_registry, requester, person_id, role, summary, option_id)
            # On the map beside the seat's character (the VTT's place_person; their wiki location follows).
            from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
                play_context,
            )

            seat_id, _marks = await asyncio.to_thread(play_context, requester, self.model_registry, chat.id)
            await place_in_scene(self.model_registry, requester, wiki, person_id, seat_id)
            if drawing:
                yield step(3, str(steps["picture"]))
                # 4. A portrait, stored as an asset and set as their picture.
                try:
                    portrait = portrait_picture_prompt({"name": name, "description": fields["description"]})
                    image = await self._draw(portrait)
                    asset_id = await store_picture(self.model_registry, requester, name, image)
                    if asset_id is not None:
                        await update_person(self.model_registry, requester, person_id, {"picture": asset_id})
                except HTTPException:
                    pass
            yield step(total, str(steps["picture"] if drawing else steps["sheet"]))
            yield frame("done", {"person_id": person_id, "name": name})

        async def safe() -> AsyncIterator[str]:
            try:
                async for piece in heartbeat_iter(authored(), HEARTBEAT_SECONDS):
                    yield piece
            except HTTPException as error:
                detail = error.detail.get("message") if isinstance(error.detail, dict) else str(error.detail)
                yield frame("error", {"detail": detail or "The NPC could not be authored"})

        return event_stream(safe())

    @custom_route(
        method="POST",
        path="/ensure_person",
        input_model=EnsurePersonRequestEnvelope,
        output_model=EnsurePersonEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Someone the narrator voiced, made a GM-only wiki person and added to the chat's cast",
    )
    async def ensure_person_route(self, body: EnsurePersonRequestEnvelope) -> EnsurePersonEnvelope:
        asked = body.ensure_person
        chats = self._manager(ChatManager)
        chat = chats.get(id=asked.chat_id)
        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        requester = str(self.requester.id)
        name, line = asked.name.strip(), asked.line.strip()
        person = await ensure_person(self.model_registry, requester, wiki, name, line) if wiki is not None else None
        if person is None:
            raise HTTPException(
                status_code=409,
                detail={"message": "The wiki can't make this person here", "code": "no_wiki_person"},
            )
        cast = list(chat.character_ids or [])
        if person["id"] not in cast:
            chats.update(chat.id, character_ids=[*cast, str(person["id"])])
        return EnsurePersonEnvelope(
            ensure_person=EnsuredPerson(
                id=str(person["id"]), name=str(person.get("name") or asked.name), created=bool(person.get("created"))
            )
        )

    @custom_route(
        method="POST",
        path="/cut",
        input_model=CutRequestEnvelope,
        output_model=CutEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="STscript's /cut: the messages named leave the chat, their replies moving up to their parents",
    )
    async def cut_route(self, body: CutRequestEnvelope) -> CutEnvelope:
        messages = self._manager(ChatMessageManager)
        ids = list(dict.fromkeys(body.cut.message_ids))
        try:
            found = [messages.get(id=id_) for id_ in ids]
        except HTTPException as error:
            raise HTTPException(
                status_code=404,
                detail={"message": "Request searched ChatMessageModel and could not find the required record."},
            ) from error
        if len({message.chat_id for message in found}) != 1:
            raise HTTPException(
                status_code=422,
                detail={"message": "The messages cut must all be in one chat", "code": "validation_error"},
            )
        # One at a time, reading each one's parent as it now is: a cut line under another cut line
        # hands its replies on to the nearest line kept (lib/moveMessage.ts cut, the same way).
        for id_ in ids:
            message = messages.get(id=id_)
            for reply in messages.list(chat_id=message.chat_id):
                if reply.parent_id == id_:
                    messages.update_trusted(reply.id, parent_id=message.parent_id)
            messages.delete_one(id_)
        return CutEnvelope(cut=CutRequest(message_ids=ids))

    async def _ask(self, context: dict[str, Any], sampler: dict[str, Any], messages: list[dict[str, str]]) -> str:
        """The chat's model's whole answer to ``messages`` (read from its stream), or the framework's 502;
        never its thinking (Zephyrex RPG, 2026-11-23: an authored NPC's description began "<think>Thinking
        Process: …"): a thinking model is asked not to think, and any thinking it sends is taken out."""
        endpoint, key = context["endpoint"], context["key"]
        traits = traits_of({"model": endpoint.model, "traits": dict(getattr(endpoint, "traits", None) or {})})
        if traits.get("reasoning_effort"):
            sampler = {**sampler, "thinking": "off", "thinking_effort": traits.get("reasoning_effort")}
        if endpoint.api == "horde":
            return str(
                story_text(
                    await horde_text(
                        endpoint,
                        key,
                        upstream_body(endpoint, sampler, messages, "reply", template=context.get("template")),
                    )
                )
            ).strip()
        request = upstream_request(
            endpoint, key, upstream_body(endpoint, sampler, messages, "reply", template=context.get("template"))
        )
        pieces: list[str] = []
        joiner = ReasoningJoiner()
        try:
            async with (
                httpx.AsyncClient(timeout=UPSTREAM_TIMEOUT_SECONDS) as client,
                client.stream("POST", request["url"], headers=request["headers"], json=request["json"]) as upstream,
            ):
                if upstream.status_code >= 400:
                    raise HTTPException(
                        status_code=502,
                        detail={
                            "message": f"The model endpoint answered {upstream.status_code}",
                            "code": "model_refused",
                        },
                    )
                async for line in upstream.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = as_openai_payload(endpoint.api, line[len("data:") :])
                    if payload is None:
                        continue
                    if payload.strip() == "[DONE]":
                        break
                    delta = joiner.take(payload)
                    if delta is not None:
                        pieces.append(delta)
                closing = joiner.end()
                if closing is not None:
                    pieces.append(closing)
        except httpx.HTTPError as error:
            raise HTTPException(
                status_code=502,
                detail={"message": "The model endpoint could not be reached", "code": "model_unreachable"},
            ) from error
        return str(story_text("".join(pieces))).strip()

    async def _save_structured(
        self,
        asked: GenerateRequest,
        context: dict[str, Any],
        items: ItemStream,
        people: list[dict[str, Any]],
        seat_name: str,
        latest: str = "",
        outcome: dict[str, bool] | None = None,
    ) -> AsyncIterator[str]:
        """A structured turn saved, one message per speaker run: someone unnamed becomes a person of the
        campaign first (ensure_person; the operator, 2026-11-21), then the person and saved frames."""
        # What it retells (the operator, 2026-11-22: "Lots of repetition") is kept and flagged retold.
        story = set(PROMPT["story_channels"])
        earlier = [
            str(turn["content"])
            for turn in context["history"]
            if turn["channel"] in story and not turn["x_carded"] and not turn["hidden"]
        ]
        every = partial_items(items.text)
        within = every[: int(VOICE_GUARD["runaway"]["max_items"])]
        result = structured_runs(
            within,
            people,
            seat_name,
            latest,
            context.get("seat_kept") or (),
            retold_texts(within, as_seen(context, earlier), told_lines(context)),
        )
        # A runaway list is stopped at max_items (the stream's guard): the rest it said is flagged on the last run.
        if len(every) > len(within) and result["runs"]:
            last = result["runs"][-1]
            last["flags"] = with_flag(last.get("flags"), "repeated", [str(every[len(within)]["text"])], seat_name)
        if asked.mode != "narrate":
            # A voice writes for itself alone (the operator: no character writes for the others): another's lines are
            # kept, on their own runs, and flagged.
            for run in result["runs"]:
                if run["speaker_id"] != context["speaker_id"]:
                    run["flags"] = with_flag(
                        run.get("flags"), "voice_others", [str(line["text"]) for line in run["lines"]], seat_name
                    )
        async for piece in self._save_runs(asked, context, result["runs"], people, outcome, "", seat_name):
            yield piece

    def _saved_under(self, chat_id: Any, asked: GenerateRequest) -> str | None:
        """The parent of a turn's saved lines: the leaf itself for another telling (beside), else _append_under."""
        return asked.leaf_id if asked.beside else self._append_under(chat_id, asked.leaf_id)

    def _append_under(self, chat_id: Any, leaf_id: str | None) -> str | None:
        """Where a turn's saved lines go: under the newest line that descends from the turn's leaf (the operator,
        2026-11-25: "putting an action and a GM message in the same turn put each on a fork of the conversation"),
        so a line the person sent while the turn ran, a GM question, is followed, never forked beside."""
        if leaf_id is None:
            return None
        return newest_below(self._manager(ChatMessageManager).list(chat_id=chat_id), leaf_id)

    async def _seat_kept(
        self, context: dict[str, Any], parts: Sequence[str], seat_name: str, latest: str, asked: GenerateRequest
    ) -> frozenset[str]:
        """The sentences the seat cut would stop at that the decider surely reads as only the seat's declared action
        told (contract voice_guard.seat_declared), one question each; none when the person declared nothing."""
        hits = list(dict.fromkeys(hit for part in parts for hit in seat_hits(part, seat_name)))
        if not hits or not latest.strip():
            return frozenset()
        spec = VOICE_GUARD["seat_declared"]
        about = SimpleNamespace(chat_id=str(context["chat"].id), leaf_id=asked.leaf_id)
        fill = {"seat": seat_name, "declared": latest.strip()}
        cleared: set[str] = set()
        for hit in hits:
            values = {**fill, "sentence": hit}
            state = template_filled(str(spec["state"]), values)
            question = template_filled(str(spec["question"]), values)
            answers = await self._decide(
                "seat_declared",
                about,
                state,
                {"told": {"type": "choice", "instructions": question, "criteria": [spec["declared"], spec["more"]]}},
            )
            answer = (answers or {}).get("told") or {}
            sure = answer.get("probability")
            if answer.get("choice") == spec["declared"] and float(sure if sure is not None else 1) >= spec["certainty"]:
                cleared.add(hit)
        return frozenset(cleared)

    def _save_plain(self, asked: GenerateRequest, context: dict[str, Any], text: str, seat_name: str) -> str | None:
        """A plain reply saved as one line under the turn's leaf (the narrator's, or the speaker's), as the model wrote
        it, with what the checks found kept beside it (OutputFlags; the operator, 2026-12-13: nothing a model writes is
        dropped, cut or rewritten on its own), then `saved {messages}` as a structured turn's. None only for an empty
        reply: there is nothing to keep, and the page asks once more."""
        narrating = asked.mode == "narrate" or context.get("speaker_id") is None
        thinking, reply = split_reasoning(text)
        flags: Any = None
        if not narrating:
            # A voice's reply is its own words, never the narrator's (the build87 suite, chat 23783e70, line a215319b:
            # Garrow Blackthorn's turn came back "Narrator: [Screen: Cogitator] SUCCESS: Turn Undead ..."): flagged.
            # Found before story_form, which takes the narrator's label off every line (79c4658) and with it the mark.
            label = re.search(rf"^\s*{re.escape(PLAYER_LINES['narrator'])}:", reply, flags=re.MULTILINE | re.IGNORECASE)
            if label is not None:
                flags = with_flag(flags, "voice_narrated", [reply[label.start() :]], seat_name)
        # The reply's own form read (a banner, a code fence and the narrator's `Narrator:` label are the protocol's, not
        # the story's words: the build80 suite, chat dc2c5286); what it says is kept whole.
        kept = story_form(reply).strip()
        if not kept:
            return None
        flags = with_flag(flags, "stepped_out", meta_lines(kept), seat_name)
        flags = with_flag(flags, "retold", company_lines(kept), seat_name)
        flags = merged(
            context.pop("turn_flags", None),
            flags,
            checks_found(kept, seat_name, context.get("seat_kept") or (), narrating),
            seat=seat_name,
        )
        whole = f"<think>{thinking}</think>{kept}" if thinking else kept
        role = "narrator" if narrating else "character"
        speaker = None if narrating else str(context["speaker_id"])
        created = self._manager(ChatMessageManager).create(
            chat_id=context["chat"].id,
            parent_id=self._saved_under(context["chat"].id, asked),
            role=role,
            # The table GM's answer is the GM's, out of the story (the operator, 2026-11-25: "That also should've been
            # a GM response not a narrator one"): a table turn saves on the gm channel.
            channel="gm" if asked.mode == "table" else "ic",
            speaker_character_id=speaker,
            swipes=[whole],
            generated=True,
            flags=flags,
        )
        return frame(
            "saved",
            {
                "messages": [
                    {
                        "id": str(created.id),
                        "role": role,
                        "speaker_character_id": speaker,
                        "text": whole,
                        "flags": created.flags,
                    }
                ]
            },
        )

    async def _save_runs(
        self,
        asked: GenerateRequest,
        context: dict[str, Any],
        runs: list[dict[str, Any]],
        people: list[dict[str, Any]],
        outcome: dict[str, bool] | None = None,
        thinking: str = "",
        seat_name: str = "",
    ) -> AsyncIterator[str]:
        """Runs saved as messages under the turn's leaf, one per run (someone unnamed made a person of the
        campaign first), then `saved {messages}`; the turn's thinking kept on the first. Each line's words are kept
        as written, and what the checks find (the run's own flags, the save-time checks, the turn's: rolled dice or a
        step out of the story) is kept on the message (OutputFlags)."""
        # A banner is never part of the story's lines (the operator, 2026-11-24: "it should trigger as a result
        # of the GM transitioning scenes in the vtt only"): the reply's form is read (story_form), its words kept.
        runs = [
            {**run, "lines": lines}
            for run in runs
            if (
                lines := [
                    {**line, "text": story_form(str(line.get("text") or ""))}
                    for line in run.get("lines") or []
                    if story_form(str(line.get("text") or "")).strip()
                ]
            )
        ]
        if not runs:
            return
        turn_flags = context.pop("turn_flags", None)
        chat = context["chat"]
        chats = self._manager(ChatManager)
        messages = self._manager(ChatMessageManager)
        requester = str(self.requester.id)
        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        known = list(people)
        cast = list(chat.character_ids or [])
        made: dict[str, str] = {}
        parent = self._saved_under(chat.id, asked)
        saved: list[dict[str, Any]] = []
        for index, given in enumerate(runs):
            run = given
            name = run["speaker_name"]
            if name is not None:
                if name.lower() not in made and wiki is not None:
                    line = str(run["lines"][0]["text"])
                    person = await ensure_person(self.model_registry, requester, wiki, name, line)
                    if person is not None:
                        made[name.lower()] = str(person["id"])
                        known.append({"id": str(person["id"]), "name": name})
                        if str(person["id"]) not in cast:
                            cast = [*cast, str(person["id"])]
                            chats.update(chat.id, character_ids=cast)
                        yield frame("person", {"name": name, "id": str(person["id"])})
                if name.lower() in made:
                    run = {**run, "speaker_id": made[name.lower()], "speaker_name": None}
            if run["speaker_id"] is not None and run["speaker_id"] not in cast:
                # Whoever speaks is in the chat before their line is saved (a message's speaker must be).
                cast = [*cast, str(run["speaker_id"])]
                chats.update(chat.id, character_ids=cast)
            text = run_text(run, known)
            narrated = run["speaker_id"] is None
            flags = merged(
                turn_flags if index == 0 else None,
                run.get("flags"),
                with_flag(None, "stepped_out", meta_lines(text), seat_name),
                with_flag(None, "retold", company_lines(text), seat_name),
                checks_found(text, seat_name, context.get("seat_kept") or (), narrated),
                seat=seat_name,
            )
            text = f"{thinking}{text}" if index == 0 and thinking else text
            created = messages.create(
                chat_id=chat.id,
                parent_id=parent,
                role="narrator" if run["speaker_id"] is None else "character",
                channel="gm" if asked.mode == "table" else "ic",
                speaker_character_id=run["speaker_id"],
                swipes=[text],
                generated=True,
                flags=flags,
            )
            parent = str(created.id)
            saved.append(
                {
                    "id": parent,
                    "role": "narrator" if run["speaker_id"] is None else "character",
                    "speaker_character_id": run["speaker_id"],
                    "text": text,
                    "flags": created.flags,
                }
            )
        if outcome is not None:
            outcome["saved"] = True
        yield frame("saved", {"messages": saved})

    @custom_route(
        method="POST",
        path="/turn",
        input_model=GenerateEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        # 204 is returned, not declared: FastAPI refuses a declared 204 on a route the framework gives a body.
        response_class=Response,
        openapi_tags=("AI Chat",),
        summary="A turn begun on the server (204): it runs on its own; GET /turn_stream follows it",
    )
    async def turn_route(self, body: GenerateEnvelope) -> Response:
        """Fully asynchronous turns (the operator, 2026-11-23; Turns.py): the reply runs as a server task,
        whatever happens to the person's connection."""
        from zephyrex.extensions.ai_chat.Turns import begin_turn  # type: ignore[import-not-found]

        chat_id = body.generate.chat_id
        self._manager(ChatManager).get(id=chat_id)  # an unknown chat is refused here, as for every route

        body = GenerateEnvelope(generate=body.generate.model_copy(update={"server_save": True}))

        async def run() -> AsyncIterator[str]:
            response = await self.generate_route(body)
            return (
                chunk if isinstance(chunk, str) else bytes(chunk).decode() async for chunk in response.body_iterator
            )

        def failed(error: BaseException) -> str:
            detail = getattr(error, "detail", None)
            message = detail.get("message") if isinstance(detail, dict) else (str(detail) if detail else "")
            from zephyrex.extensions.ai_chat.Turns import TurnLostError

            # A lost turn's frame is made ahead, at the start, in case it's needed: nothing failed then.
            if not isinstance(error, TurnLostError):
                logger.info(f"turn on chat {chat_id} failed: {error!r}")
            return frame("error", {"detail": message or "The reply failed"})

        turn = await begin_turn(
            str(self.requester.id), chat_id, run, HEARTBEAT, failed, frame("done", {"stopped": True, "dropped": 0})
        )
        if turn is None:
            raise HTTPException(
                status_code=409, detail={"message": "A turn is already running on this chat", "code": "turn_running"}
            )
        return Response(status_code=204)

    @custom_route(
        method="POST",
        path="/builder_pick",
        input_model=BuilderPickRequestEnvelope,
        output_model=BuilderPickedEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="A character's open creation choices picked from a concept, only among the builder's own options",
    )
    async def builder_pick_route(self, body: BuilderPickRequestEnvelope) -> BuilderPickedEnvelope:
        from zephyrex.extensions.ai_chat.BuilderPick import (  # type: ignore[import-not-found]
            BUILDER_PICK,
            only_done,
            open_choices,
            pick_question,
            pick_state,
            picked_option,
        )

        asked = body.builder_pick
        requester = str(self.requester.id)
        read = loaded_ability(self.model_registry, "rpg_builder", "builder_choices")
        choose = loaded_ability(self.model_registry, "rpg_builder", "choose")
        if read is None or choose is None:
            raise HTTPException(
                status_code=422, detail={"message": "This game has no character builder", "code": "no_builder"}
            )

        async def called(ability: Any, *args: Any, **kwargs: Any) -> Any:
            return await call_ability(ability, *args, **kwargs)

        # Starting equipment (VTT 18cec37): kits and buys are offered beside the choices and stored nowhere, so they go
        # back in on every call and to finish_build. An older VTT has no equipment to offer, and its kit is option A.
        kit_kinds: dict[str, str] = dict(BUILDER_PICK["kit_kinds"])
        buy_kind = str(BUILDER_PICK["buy_kind"])
        kitted = "equipment" in inspect.signature(read).parameters
        kits: dict[str, str] = {}
        bought: list[str] = []

        async def choices() -> Any:
            if kitted:
                return await called(read, requester, asked.person_id, equipment=True, kits=kits, buy=bought)
            return await called(read, requester, asked.person_id)

        builder = await choices()
        if not isinstance(builder, Mapping):
            raise HTTPException(
                status_code=422, detail={"message": "This game has no character builder", "code": "no_builder"}
            )
        picked: list[dict[str, str]] = []
        left: list[str] = []
        #: Kits answered or left to option A, and the buy once it is done: never asked again.
        settled: set[str] = set()
        spent = None
        # In step order, one choice at a time: a later choice's options can depend on an earlier pick.
        while True:
            tried = {*left, *settled, *(pick["kind"] for pick in picked if pick["kind"] != buy_kind)}
            choice = next((one for one in open_choices(builder) if str(one["kind"]) not in tried), None)
            if choice is None:
                break
            kind = str(choice["kind"])
            # Buying ends when the gold affords nothing more, or a buy left the gold where it was.
            if kind == buy_kind and (only_done(choice) or (spent is not None and choice.get("note") == spent)):
                settled.add(kind)
                continue
            answers = await self._decide(
                f"Builder: {kind}", asked, pick_state(asked.concept, picked), {"pick": pick_question(choice)}
            )
            option = picked_option(choice, (answers or {}).get("pick"))
            if kind in kit_kinds or kind == buy_kind:
                # A kit unanswered is the VTT's option A; a buy unanswered, or done, ends the buying.
                key = None if option is None else str(option.get("key") or "")
                if not key or key == BUILDER_PICK["buy_done"]:
                    settled.add(kind)
                    continue
                if kind == buy_kind:
                    spent = choice.get("note")
                    bought.append(key)
                else:
                    kits[kit_kinds[kind]] = key
                    settled.add(kind)
                picked.append({"kind": kind, "trait_id": "", "name": str(option["name"])})
            else:
                if option is None:
                    left.append(kind)
                    continue
                try:
                    await called(choose, requester, asked.person_id, kind, str(option["trait_id"]))
                except HTTPException:
                    left.append(kind)
                    continue
                picked.append({"kind": kind, "trait_id": str(option["trait_id"]), "name": str(option["name"])})
            try:
                builder = await choices()
            except HTTPException:
                # The VTT refused the last buy (422: more than the gold covers): it is taken back and buying ends.
                if kind != buy_kind:
                    raise
                bought.pop()
                picked.pop()
                settled.add(kind)
                builder = await choices()
            if not isinstance(builder, Mapping):
                break
        # The sheet finished from those picks by the VTT's own creation rules: the standard array by class, hit points,
        # proficiency, level, the granted skills and features and the starting kit (rpg_builder's finish_build). Choices
        # alone left a sheet with no scores or hit points (run105e's described, 2026-12-08: Garrow Venn, Barbarian,
        # fought twelve rounds at no hit points with no weapon, and every swing matched nothing). An older VTT has no
        # such ability, and a pick left open is the VTT's gap to report, never guessed here.
        finish = loaded_ability(self.model_registry, "rpg_builder", "finish_build")
        if finish is not None and picked and not left:
            try:
                if kitted:
                    await called(finish, requester, asked.person_id, kits=kits, buy=bought)
                else:
                    await called(finish, requester, asked.person_id)
            except HTTPException:
                pass
        return BuilderPickedEnvelope(builder_pick=BuilderPicked(picked=picked, left=left))

    @custom_route(
        method="GET",
        path="/present",
        output_model=PresentEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Who the GM's context holds present in the chat's scene, from the same reading a turn uses",
    )
    async def present_route(self, chat_id: str) -> PresentEnvelope:
        from zephyrex.extensions.ai_chat.BLL_AI_Session import (  # type: ignore[import-not-found,unused-ignore]
            play_context,
        )

        chat = self._manager(ChatManager).get(id=chat_id)
        rows = self._manager(ChatMessageManager).list(chat_id=chat.id)
        leaf = max(rows, key=lambda message: (str(message.created_at), str(message.id))) if rows else None
        playing_id, _marks = await asyncio.to_thread(play_context, str(self.requester.id), self.model_registry, chat.id)
        _assembled, _request, _sampler, _active, context = await asyncio.to_thread(
            self._inputs,
            GenerateRequest(chat_id=chat.id, leaf_id=str(leaf.id) if leaf else None, mode="narrate"),
            False,
            "summary",
        )
        story = set(PROMPT["story_channels"])
        story_turns = [
            turn
            for turn in context["history"]
            if turn["channel"] in story and not turn["x_carded"] and not turn["hidden"]
        ]
        wiki = wiki_campaign_for(self._manager(CampaignFrameManager), chat.campaign_id)
        scene = await scene_now(self.model_registry, str(self.requester.id), wiki)
        tokens = await self._scene_tokens(chat)
        present = present_people(chat, playing_id, context["world"], story_turns, tokens)
        return PresentEnvelope(
            present=Present(
                person_ids=[str(one["id"]) for one in present],
                scene={"id": str(scene["id"]), "name": scene.get("name")} if scene is not None else None,
                source="vtt" if tokens is not None else "story",
            )
        )

    @custom_route(
        method="GET",
        path="/turn_stream",
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        response_class=StreamingResponse,
        openapi_tags=("AI Chat",),
        summary="A chat's turn followed: its frames from `start` (0 replays the whole reply), then live",
    )
    async def turn_stream_route(self, chat_id: str, start: int = 0) -> StreamingResponse:
        from zephyrex.extensions.ai_chat.Turns import turn_now

        turn = await turn_now(str(self.requester.id), chat_id)
        if turn is None:
            raise HTTPException(status_code=404, detail={"message": "No turn on this chat", "code": "no_turn"})
        return event_stream(turn.follow(start, HEARTBEAT, HEARTBEAT_SECONDS))

    @custom_route(
        method="GET",
        path="/processing",
        output_model=ProcessingEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Whether a chat's conversation processing is in progress (a turn, its formatting, a decision)",
    )
    async def processing_route(self, chat_id: str) -> ProcessingEnvelope:
        """The operator, 2026-11-24: "There should be an endpoint for 'conversation processing in progress' that
        the page calls to determine whether to show the stop button ... It can't disappear mid generation or
        while waiting for formatting." True from a turn's post until its reply is formatted and saved, and
        while any of the chat's decisions is still running."""
        from zephyrex.extensions.ai_chat.BLL_AI_Review import DecisionCallManager
        from zephyrex.extensions.ai_chat.Turns import turn_now

        await asyncio.to_thread(self._manager(ChatManager).get, id=chat_id)
        turn = await turn_now(str(self.requester.id), chat_id)
        if turn is not None and not turn.done:
            started = datetime.fromtimestamp(turn.started_at, tz=UTC).isoformat()
            return ProcessingEnvelope(processing=Processing(processing=True, stage=turn.stage, started_at=started))
        # Only the running calls, by their index, off the event loop (the operator, 2026-11-30: "This chat could
        # not be loaded"): every open chat asks this every 1.5 s, and reading all of a chat's calls each time,
        # thousands of rows, held the whole server up.
        calls = self._manager(DecisionCallManager)
        running = conversation_decisions(await asyncio.to_thread(calls.list, chat_id=chat_id, status="running"))
        if running:
            first = min(running, key=lambda call: str(call.created_at))
            return ProcessingEnvelope(
                processing=Processing(
                    processing=True, stage="deciding", started_at=str(first.created_at), purpose=str(first.purpose)
                )
            )
        return ProcessingEnvelope(processing=Processing(processing=False))

    @custom_route(
        method="POST",
        path="/turn_stop",
        input_model=TurnStopRequestEnvelope,
        output_model=TurnStoppedEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="A chat's running turn interrupted on the server (Stop is its own request)",
    )
    async def turn_stop_route(self, body: TurnStopRequestEnvelope) -> TurnStoppedEnvelope:
        from zephyrex.extensions.ai_chat.Turns import stop_now

        stopped = await stop_now(str(self.requester.id), body.turn_stop.chat_id)
        return TurnStoppedEnvelope(turn_stop=TurnStopped(chat_id=body.turn_stop.chat_id, stopped=stopped))

    @custom_route(
        method="POST",
        path="/generate",
        input_model=GenerateEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        response_class=StreamingResponse,
        openapi_tags=("AI Chat",),
        summary="A character's next reply, streamed",
    )
    async def generate_route(self, body: GenerateEnvelope) -> StreamingResponse:
        # Paused (A25): no story turns until the table resumes; the table GM still answers. Checked
        # first, so a refused turn moves no lore timer.
        if body.generate.mode != "table":
            try:
                paused = bool(self._manager(ChatManager).get(id=body.generate.chat_id).paused)
            except HTTPException:
                paused = False  # an unknown chat is refused by _inputs, as for every route
            if paused:
                raise HTTPException(
                    status_code=409, detail={"message": "The table has paused the game", "code": "paused"}
                )

        # A current scene with no picture gets a battlemap drawn, in the background, once (Battlemap.py).
        task = asyncio.ensure_future(self._battlemap_quietly(body.generate.chat_id))
        _BATTLEMAP_TASKS.add(task)
        task.add_done_callback(_BATTLEMAP_TASKS.discard)

        # The prompt's build (memories, then the world and the lore) runs as a task: one done within
        # FIRST_ANSWER_SECONDS is answered as before; a slower one opens the stream at once with heartbeats,
        # so no proxy times out on it (build37's 504 on a character's reply).
        async def prepare() -> Any:
            memories = await self._memories(body.generate)
            return await asyncio.to_thread(self._inputs, body.generate, True, "reply", memories)

        preparing = asyncio.ensure_future(prepare())
        await asyncio.wait({preparing}, timeout=FIRST_ANSWER_SECONDS)
        if preparing.done():
            return await self._reply(body, preparing.result())

        async def late() -> AsyncIterator[str]:
            yield HEARTBEAT
            prepared: Any = None
            try:
                async for got in heartbeat_wait(preparing, HEARTBEAT_SECONDS):
                    if got is None:
                        yield HEARTBEAT
                    else:
                        prepared = got
                response = await self._reply(body, prepared)
            except HTTPException as error:
                detail = error.detail.get("message") if isinstance(error.detail, dict) else str(error.detail)
                yield frame("error", {"detail": detail or "The reply failed"})
                return
            async for chunk in response.body_iterator:
                yield chunk if isinstance(chunk, str) else bytes(chunk).decode()

        return event_stream(late())

    async def _reply(self, body: GenerateEnvelope, prepared: Any) -> StreamingResponse:
        """The reply's stream from its prepared inputs (generate_route)."""
        assembled, request, _sampler, _active, _context = prepared
        self._save_variables(body.generate.chat_id, assembled.variables)
        self._snapshot(body.generate, _context, request)
        if _context["endpoint"].api == "horde":
            # AI Horde (A48): asked as a job, then answered as one text completion would be.
            text = await horde_text(_context["endpoint"], _context["key"], request["json"])

            async def answered() -> AsyncIterator[str]:
                if assembled.prefill:
                    yield frame("delta", {"text": assembled.prefill})
                joiner = ReasoningJoiner()
                delta = joiner.take(json.dumps({"choices": [{"text": text}]}))
                if delta is not None:
                    yield frame("delta", {"text": delta})
                closing = joiner.end()
                if closing is not None:
                    yield frame("delta", {"text": closing})
                yield frame("done", {"dropped": assembled.dropped})

            return event_stream(answered())
        structured = (
            body.generate.structured
            and body.generate.mode in STRUCTURED_MODES
            and not assembled.prefill
            and _context["endpoint"].api not in ("text", *NATIVE_APIS)
        )
        if structured:
            request = {**request, "json": structured_request(request["json"], _context)}
        client = httpx.AsyncClient(timeout=UPSTREAM_TIMEOUT_SECONDS)

        def asked(body_json: dict[str, Any]) -> Any:
            return client.send(
                client.build_request("POST", request["url"], headers=request["headers"], json=body_json), stream=True
            )

        # A model that answers (or refuses) at once is read as before; one still loading gets a stream of
        # heartbeats until it answers, so no proxy times out on a silent wait (build33's 504).
        pending = asyncio.ensure_future(asked(request["json"]))
        await asyncio.wait({pending}, timeout=FIRST_ANSWER_SECONDS)
        if pending.done():
            try:
                first = pending.result()
            except httpx.HTTPError as error:
                await client.aclose()
                raise HTTPException(
                    status_code=502,
                    detail={"message": "The model endpoint could not be reached", "code": "model_unreachable"},
                ) from error
            if first.status_code >= 400:
                await first.aclose()
                await client.aclose()
                raise HTTPException(
                    status_code=502,
                    detail={"message": f"The model endpoint answered {first.status_code}", "code": "model_refused"},
                )

        seat_name = (
            str(_context["persona"]["name"])
            if _context["persona"] is not None and _context["playing_id"] is not None
            else ""
        )
        # Each with how the party sees them unnamed among their aliases, so a line the model gives to "The barrel-armed
        # landlady" is Mags Thornbury's (run100's chaos-corin, chat c4db49d3: saved as a narrator's under that label).
        people = described_people(
            [{"id": str(one["id"]), "name": str(one["name"])} for one in _context["cast"]], _context.get("naming") or []
        )
        story_channels = set(PROMPT["story_channels"])
        # The person's latest line: a structured beat that only echoes it is no answer (Structured.py).
        latest = next(
            (
                str(turn["content"])
                for turn in reversed(_context["history"])
                if by_person(turn, _context["playing_id"]) and turn["channel"] in story_channels
            ),
            "",
        )

        flags: dict[str, Any] = {"stalled": False, "overthought": False, "told": "", "thought": "", "saved": False}

        async def answer(upstream: Any, items: ItemStream | None, budget: bool = True) -> AsyncIterator[str]:
            """One pass over the model's stream: deltas or item events, heartbeats in any pause, stopped
            at the seat's item, a runaway, or a stall."""
            told = ""
            stopped = False
            ended = 0
            last = time.monotonic()
            heard = False
            # The stream's first output and its end, to the millisecond (the operator, 2026-11-26: "ms timestamps
            # for everything ... Dispatch and response"); loguru stamps each line's time in ms.
            opened = time.monotonic()
            logger.info("generate %s (chat %s): stream opened", body.generate.mode, body.generate.chat_id)

            def prose(delta: str) -> list[str]:
                """A piece of prose as a delta, stopped at the blank line after the runaway paragraph limit
                (VoiceGuard.py paragraph_cut): a structural stop, never mid-sentence."""
                nonlocal told, stopped
                combined = told + delta
                cut = paragraph_cut(combined)
                piece = delta if cut < 0 else combined[len(told) : max(cut, len(told))]
                stopped = cut >= 0
                if stopped:
                    # The stop is said on the saved line, never hidden (contract output_flags): the line it repeated,
                    # or how it went on past the limit.
                    rest = combined[cut:].strip()
                    flags["runaway"] = ("repeated" if repeat_cut(combined) == cut else "ran_on", rest)
                told += piece
                return [frame("delta", {"text": piece})] if piece else []

            def shown(delta: str) -> list[str]:
                """The frames for one piece of the answer: item events, or a delta where it isn't structured."""
                nonlocal stopped, ended
                if items is None:
                    return prose(delta)
                was = items.mode
                events = items.feed(delta)
                if items.mode == "text":
                    # Prose after all: everything so far goes as deltas, the client's text path.
                    return prose(items.text if was == "unknown" else delta)
                ended += sum(1 for event in events if event["type"] == "item_end")
                stopped = ended >= int(VOICE_GUARD["runaway"]["max_items"])
                # An item's start is flat, as the client reads it (replyStream.ts): {index, kind, speaker, …}.
                return [
                    frame(
                        event["type"],
                        event["item"]
                        if event["type"] == "item_start"
                        else {key: value for key, value in event.items() if key != "type"},
                    )
                    for event in events
                ]

            joiner = ReasoningJoiner()
            # Thinking goes to the client as it is (kept on the line, shown folded); only the answer meets
            # the guards. Past the budget the block is closed and the turn asked again without (Thinking.py).
            splitter = ThinkSplitter()

            def parts(pieces: list[tuple[str, str]]) -> list[str]:
                out: list[str] = []
                for kind, text in pieces:
                    if kind == "think":
                        flags["thought"] = str(flags["thought"]) + text
                        out.append(frame("delta", {"text": text}))
                    else:
                        out += shown(text)
                return out

            async for line in heartbeat_lines(upstream, HEARTBEAT_SECONDS):
                if line is None:
                    if time.monotonic() - last >= (STALL_AFTER_SECONDS if heard else STALL_FIRST_SECONDS):
                        # Gone quiet without closing: the reply ends with what came.
                        flags["stalled"] = True
                        break
                    yield HEARTBEAT
                    continue
                last = time.monotonic()
                if not line.startswith("data:"):
                    continue
                payload = as_openai_payload(_context["endpoint"].api, line[len("data:") :])
                if payload is None:
                    continue
                if payload.strip() == "[DONE]":
                    break
                delta = joiner.take(payload)
                if delta is not None:
                    if not heard:
                        logger.info(
                            "generate %s (chat %s): first output after %d ms",
                            body.generate.mode,
                            body.generate.chat_id,
                            int((time.monotonic() - opened) * 1000),
                        )
                    heard = True
                    for piece in parts(splitter.take(delta)):
                        yield piece
                if budget and splitter.inside and splitter.over_budget():
                    flags["overthought"] = True
                    break
                if (items is not None and items.cut) or stopped:
                    # The seat's turn, or a runaway: nothing after it is kept.
                    break
            closing = joiner.end()
            if not stopped:
                for piece in parts(splitter.take(closing or "") + splitter.end()):
                    yield piece
            # The prose this pass told (no thinking): what the reformat model reads.
            flags["told"] = told
            logger.info(
                "generate %s (chat %s): stream ended after %d ms, %d chars%s",
                body.generate.mode,
                body.generate.chat_id,
                int((time.monotonic() - opened) * 1000),
                len(told),
                " (stalled)" if flags["stalled"] else "",
            )

        async def events() -> AsyncIterator[str]:
            # The reply begins with its prefill, so what's kept is the whole reply.
            if assembled.prefill:
                yield frame("delta", {"text": assembled.prefill})
            upstream: Any = None
            try:
                if not pending.done():
                    yield HEARTBEAT
                async for got in heartbeat_wait(pending, HEARTBEAT_SECONDS):
                    if got is None:
                        yield HEARTBEAT
                    else:
                        upstream = got
                if upstream.status_code >= 400:
                    yield frame("error", {"detail": f"The model endpoint answered {upstream.status_code}"})
                    return
                items = ItemStream(people, seat_name) if structured else None
                async for piece in answer(upstream, items):
                    yield piece
                if flags["overthought"]:
                    # Thought past the budget: the turn asked again without thinking, so it answers.
                    logger.info(f"thinking past {THINKING['max_chars']} chars: asked again without it")
                    await upstream.aclose()
                    upstream = None
                    without = {**request["json"], **thinking_fields("off", _sampler.get("thinking_effort"))}
                    again = asyncio.ensure_future(asked(without))
                    async for got in heartbeat_wait(again, HEARTBEAT_SECONDS):
                        if got is None:
                            yield HEARTBEAT
                        else:
                            upstream = got
                    if upstream.status_code >= 400:
                        yield frame("error", {"detail": f"The model endpoint answered {upstream.status_code}"})
                        return
                    items = ItemStream(people, seat_name) if structured else None
                    async for piece in answer(upstream, items, budget=False):
                        yield piece
                # What the seat cut would stop at, read against the person's latest line first: a sentence that only
                # tells their declared action is kept (contract voice_guard.seat_declared; the operator, 2026-12-13).
                if (body.generate.mode == "narrate" or _context.get("speaker_id") is None) and seat_name:
                    told_parts = (
                        [
                            str(one["text"])
                            for one in partial_items(items.text)
                            if one["fields"].get("kind") == "narrate"
                        ]
                        if items is not None and items.mode == "json"
                        else [str(flags["told"])]
                    )
                    _context["seat_kept"] = await self._seat_kept(
                        _context, told_parts, seat_name, latest, body.generate
                    )
                # Mechanics are never a model's (Zephyrex RPG's live test, 2026-11-23: "Tam Quickfoot rolls Initiative:
                # [roll=1d20+6]"; Mechanics.py), and a story turn's voice stays in the story (live run 4): a reply that
                # rolled dice itself or spoke to the table is saved as written and flagged, never discarded and asked
                # again (the operator, 2026-12-13: "No content should every be auto discarded"). Checked before the
                # save, so the flags go on the turn's first line.
                told_text = str(flags["told"])
                if flags.get("runaway"):
                    kind, rest = flags["runaway"]
                    _context["turn_flags"] = with_flag(_context.get("turn_flags"), kind, [rest], seat_name)
                if body.generate.mode != "table" and told_text.strip():
                    rolled = invented_rolls(told_text)
                    if rolled:
                        _context["turn_flags"] = with_flag(_context.get("turn_flags"), "rolled_dice", rolled, seat_name)
                        yield frame("mechanics_problem", {"spans": rolled, "note": "; ".join(rolled)})
                    voiced = story_voice_problem(told_text)
                    if voiced is not None:
                        _context["turn_flags"] = with_flag(
                            _context.get("turn_flags"), "stepped_out", [told_text], seat_name
                        )
                        yield frame("voice_problem", {**voiced, "note": story_voice_note(), "reason": "story_voice"})
                if items is not None and items.mode == "json":
                    outcome = {"saved": False}
                    async for piece in self._save_structured(
                        body.generate, _context, items, people, seat_name, latest, outcome
                    ):
                        yield piece
                    flags["saved"] = outcome["saved"]
                reformatted: dict[str, Any] | None = None
                if (
                    not structured
                    and not flags["saved"]
                    and body.generate.mode == "narrate"
                    and str(flags["told"]).strip()
                ):
                    # Structure without trusting the narrator (the operator, 2026-11-23; Reformat.py): the
                    # finished prose re-sorted by a small model among the people present.
                    yield frame("stage", {"stage": "formatting"})
                    reformatting = asyncio.ensure_future(
                        self._reformat(_context, str(flags["told"]), seat_name, body.generate.leaf_id)
                    )
                    async for got in heartbeat_wait(reformatting, HEARTBEAT_SECONDS):
                        if got is None:
                            yield HEARTBEAT
                        else:
                            reformatted = got
                            yield frame("reformat", got)
                if body.generate.mode == "table" and str(flags["told"]).strip():
                    # The table GM's own voice (the operator, 2026-11-23; TableVoice.py): an answer as someone in the
                    # story or as an assistant is saved as written and flagged.
                    problem = table_voice_problem(str(flags["told"]))
                    if problem is not None:
                        _context["turn_flags"] = with_flag(
                            _context.get("turn_flags"), "table_voice", [str(flags["told"])], seat_name
                        )
                        yield frame(
                            "voice_problem", {**problem, "note": table_voice_note(problem), "reason": "table_voice"}
                        )
                # The chat's multi_actor (the operator, 2026-11-24; on by default): one reply may voice several.
                settings = getattr(_context["chat"], "group_settings", None) or {}
                multi = settings.get("multi_actor") is not False

                def unsaved(why: str) -> None:
                    # A reply the server keeps none of is said in the log with why and how it began (the operator's
                    # Missing Merchant, 2026-12-12: two replies to a resent line, 676 and 228 characters, ended with
                    # nothing saved and nothing in the log to say why).
                    logger.warning(
                        "generate %s (chat %s): nothing saved (%s): %r",
                        body.generate.mode,
                        body.generate.chat_id,
                        why,
                        str(flags["told"])[:240],
                    )

                if body.generate.server_save and not flags["saved"] and not str(flags["told"]).strip():
                    unsaved("the reply was empty")
                if body.generate.server_save and not flags["saved"] and str(flags["told"]).strip():
                    # An asynchronous turn is saved by the server (the operator, 2026-11-23: "on reconnecting the
                    # result is there"): the reformatted runs, else the reply as one line, in the shape a
                    # structured turn's `saved` has.
                    yield frame("stage", {"stage": "saving"})
                    if reformatted is not None and reformatted.get("reformatted") and reformatted.get("runs"):
                        # Multi-actor off (each speaks on their own turn): another's lines in a narration are kept and
                        # flagged, never dropped.
                        kept_runs = [
                            run
                            if multi or run.get("speaker_id") is None
                            else {
                                **run,
                                "flags": with_flag(
                                    run.get("flags"),
                                    "voice_others",
                                    [str(line["text"]) for line in run["lines"]],
                                    seat_name,
                                ),
                            }
                            for run in reformatted["runs"]
                        ]
                        async for piece in self._save_runs(
                            body.generate, _context, kept_runs, people, None, str(flags["thought"]), seat_name
                        ):
                            yield piece
                    else:
                        # No runs from the formatter: a line the reply itself credits ("Delphine Halloway (to
                        # you): ...") is still that person's own line, never narration (the operator's test-play,
                        # 2026-11-24, chat 64e11be8).
                        own = None if body.generate.mode == "narrate" else _context.get("speaker_id")
                        # Nothing is credited to someone who isn't here (chat d219ba90, 05:07: a reply opening on
                        # "Captain Vessa Doyle", who wasn't there): on a VTT scene, only those with a token on it, and
                        # the voice itself.
                        tokens = await self._scene_tokens(_context["chat"])
                        here = [
                            one
                            for one in people
                            if tokens is None or str(one["id"]) in tokens or (own and str(one["id"]) == str(own))
                        ]
                        # Another telling of one character's line (beside) is that character's alone: a line it
                        # credits to anyone else is cut, never made theirs (build94b's suite, 2026-12-03: Bramble
                        # Quickfoot's line told again came back as Vexa Nightbloom's, and Tam Coyle's as Dorn's).
                        voiced = credited_runs(
                            str(flags["told"]),
                            described_people(here, _context.get("naming") or []),
                            str(own) if own else None,
                            multi and not (body.generate.beside and own),
                            _context.get("playing_id"),
                        )
                        if voiced:
                            async for piece in self._save_runs(
                                body.generate, _context, voiced, people, None, str(flags["thought"]), seat_name
                            ):
                                yield piece
                        else:
                            plain = self._save_plain(
                                body.generate, _context, str(flags["thought"]) + str(flags["told"]), seat_name
                            )
                            if plain is not None:
                                yield plain
                            else:
                                unsaved("the seat cut left nothing")
                    # What the turn told the party, learned in the background: names said aloud, places and things
                    # (the operator, 2026-11-26: name discovery; nothing called it before).
                    from zephyrex.extensions.ai_chat.BLL_AI_Learned import (  # type: ignore[import-not-found]
                        learn_from,
                    )

                    learning = asyncio.ensure_future(
                        learn_from(
                            self.model_registry,
                            str(self.requester.id),
                            _context["chat"],
                            str(flags["told"]),
                            body.generate,
                        )
                    )
                    _BACKGROUND.add(learning)
                    learning.add_done_callback(_BACKGROUND.discard)
                yield frame("done", {"dropped": assembled.dropped, **({"stalled": True} if flags["stalled"] else {})})
            except httpx.TimeoutException:
                # Said as it is (build60's live run, 2026-11-24: a turn queued behind another on a one-at-a-time
                # model until the call timed out, and the person was told the model "stopped mid-reply").
                yield frame("error", {"detail": "The model didn't answer in time; it may be busy with another turn"})
            except httpx.HTTPError:
                yield frame("error", {"detail": "The model stopped mid-reply"})
            except asyncio.CancelledError:
                # Stop keeps what was written (Konnor's play on prod, 2026-11-25: "the stop button broke
                # continuity"): a server turn stopped mid-reply saves the text so far, cut at the seat's own act as
                # a whole reply is, so the next turn reads it. Nothing is yielded once cancelled.
                if body.generate.server_save and not flags["saved"] and str(flags["told"]).strip():
                    try:
                        self._save_plain(body.generate, _context, str(flags["thought"]) + str(flags["told"]), seat_name)
                    except Exception:  # a stopped turn's save never hides the stop itself
                        pass
                raise
            finally:
                if not pending.done():
                    pending.cancel()
                if upstream is not None:
                    await upstream.aclose()
                await client.aclose()

        return event_stream(events())
