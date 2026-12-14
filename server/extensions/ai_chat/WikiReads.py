# SPDX-License-Identifier: AGPL-3.0-or-later
"""The wiki's world entities, read through the wiki's own abilities (the composed suite: another
product is reached through its API, never its tables), under the requester's access.

- ``world_entities_page``: a campaign's entities and its setting's canon, every page.
- ``world_entities_by_id``: specific entities (a sandbox chat's persons from other campaigns), through
  ``world_entities_by_id`` when the wiki has it; none otherwise.

A reply is assembled synchronously, so an ability that answers asynchronously gives nothing.
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
from collections.abc import Sequence
from datetime import UTC, datetime
from time import monotonic
from typing import Any

from fastapi import HTTPException
from zephyrex.extensions.AbstractExtensionProvider import loaded_ability
from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Abilities import call_ability  # type: ignore[import-not-found]
from zephyrex.lib.SharedMemo import SharedMemo

WORLD_LORE: dict[str, Any] = CONTRACT["world_lore"]

#: One turn builds its prompt several times (the narration, clarify, needs_roll, next_turn, map_step, the
#: status line), and a campaign's world with its setting's canon is thousands of records (Self Hosted AI,
#: 2026-11-22: the wait was spent before the GPU). Each requester's campaign is read whole once; after
#: that only what changed since (the ability's since, tombstones included), merged by id.
_WORLD: dict[tuple[str, str], tuple[datetime, dict[str, dict[str, Any]]]] = {}
#: When each campaign's world was last read: one unread for WORLD_IDLE_SECONDS is let go (read whole again if it's
#: played again), so a worker holds the worlds being played, not every campaign it has ever served.
_WORLD_READ: dict[tuple[str, str], float] = {}
WORLD_IDLE_SECONDS = 900.0


def _forget_idle_worlds(now: float) -> None:
    for key in [one for one, at in _WORLD_READ.items() if now - at >= WORLD_IDLE_SECONDS]:
        _WORLD.pop(key, None)
        _WORLD_READ.pop(key, None)


def _sync(answer: Any) -> Any:
    if inspect.isawaitable(answer):
        close = getattr(answer, "close", None)
        if callable(close):
            close()
        return None
    return answer


def world_entities_page(model_registry: Any, requester_id: str, campaign_id: str | None) -> list[dict[str, Any]]:
    """A campaign's entities and its setting's canon, every page; none without the wiki or a campaign."""
    if campaign_id is None:
        return []
    read = loaded_ability(model_registry, "rpg_core", "world_entities")
    if read is None:
        return []
    key = (requester_id, campaign_id)
    read_at = monotonic()
    _forget_idle_worlds(read_at)
    _WORLD_READ[key] = read_at
    cached = _WORLD.get(key)
    since = cached[0] if cached is not None else None
    # Taken before reading, so a change made while the pages are read is read again next time.
    asked_at = datetime.now(UTC)
    found: list[dict[str, Any]] = []
    after: str | None = None
    for _ in range(WORLD_LORE["max_pages"]):
        limit = WORLD_LORE["page_limit"]
        try:
            # The campaign's own records only: a setting's canon comes by relevance (world_matching), never in bulk.
            answer = read(
                model_registry, requester_id, campaign_id, since=since, after=after, limit=limit, include_setting=False
            )
            page = _sync(answer)
        except HTTPException:
            # A campaign the requester can't see, or one that's gone, holds nothing for them.
            _WORLD.pop(key, None)
            _WORLD_READ.pop(key, None)
            return []
        if not isinstance(page, dict):
            return found if cached is None else list(cached[1].values())
        found.extend(page.get("world_entities") or [])
        after = page.get("next")
        if not after:
            break
    merged = dict(cached[1]) if cached is not None else {}
    for entity in found:
        merged[str(entity.get("id"))] = entity
    _WORLD[key] = (asked_at, merged)
    return list(merged.values())


def naming_for(
    model_registry: Any,
    requester_id: str,
    campaign_id: str | None,
    entities: list[dict[str, Any]],
    company: Sequence[str] = (),
) -> list[dict[str, Any]]:
    """Each person of the world as the party may name them (the operator, 2026-11-25: "NPCs should have generic
    descriptions unless the player knows their name which gets replaced as names are learned"): {id, name,
    unnamed_as, known}. known when any PC of the party knows of them (the wiki's known_names; the PCs know each
    other). `company` (the chat's own cast and the seat, the party's companions) is always known. Without the wiki's
    read, everyone is known, as before."""
    persons = [one for one in entities if one.get("kind") == "person" and one.get("name")]
    read = loaded_ability(model_registry, "rpg_core", "known_names") if campaign_id is not None else None
    party: set[str] | None = None
    if read is not None:
        try:
            answer = KNOWN.get_or_build(
                memo_key(requester_id, str(campaign_id)), lambda: _sync(read(model_registry, requester_id, campaign_id))
            )
            # No PCs, no party to learn names: a chat of the person's own characters knows everyone (the gate,
            # 2026-11-26: a sandbox character shown as "a stranger").
            if isinstance(answer, dict) and answer.get("party"):
                party = {str(one) for one in answer.get("party") or []} | {str(one) for one in company}
        except HTTPException:
            party = None
    return [
        {
            "id": str(one["id"]),
            "name": str(one["name"]),
            "unnamed_as": one.get("unnamed_as") or None,
            "known": party is None or str(one["id"]) in party,
        }
        for one in persons
    ]


def world_matching(
    model_registry: Any, requester_id: str, campaign_id: str | None, text: str
) -> list[dict[str, Any]] | None:
    """The records the text names (name, alias or keyword) plus the always-active, from the campaign and its
    setting's canon, through the wiki's key index (world_entities_matching): the narrator's relevance read.
    None without the ability, so the caller goes on without canon."""
    if not campaign_id:
        return []
    read = loaded_ability(model_registry, "rpg_core", "world_entities_matching")
    if read is None:
        return None
    try:
        page = MATCHING.get_or_build(
            memo_key(requester_id, str(campaign_id), text),
            lambda: _sync(
                read(model_registry, requester_id, campaign_id, text, limit=int(WORLD_LORE["matching_limit"]))
            ),
        )
    except HTTPException:
        return []
    rows = page.get("world_entities") if isinstance(page, dict) else None
    return list(rows) if isinstance(rows, list) else []


def world_entities_by_id(model_registry: Any, requester_id: str, ids: list[str]) -> list[dict[str, Any]]:
    """Specific entities the requester can see, by id; none without the wiki's ability."""
    if not ids:
        return []
    read = loaded_ability(model_registry, "rpg_core", "world_entities_by_id")
    if read is None:
        return []
    try:
        page = _sync(read(model_registry, requester_id, ids))
    except HTTPException:
        return []
    rows = page.get("world_entities") if isinstance(page, dict) else None
    return list(rows) if isinstance(rows, list) else []


def persons_for(
    model_registry: Any, requester_id: str, campaign_id: str | None, ids: list[str]
) -> list[dict[str, Any]]:
    """The world entities a chat's persons come from: its campaign's, and any of ``ids`` it doesn't hold
    read by id."""
    entities = world_entities_page(model_registry, requester_id, campaign_id)
    held = {str(entity["id"]) for entity in entities if entity.get("kind") == "person" and not entity.get("deleted")}
    missing = [id_ for id_ in dict.fromkeys(ids) if id_ not in held]
    return [*entities, *world_entities_by_id(model_registry, requester_id, missing)]


#: The world reads every worker shares (the framework's SharedMemo: Valkey when VALKEY_URI is set, else this process),
#: so a round's decision routes, landing on different workers, read each once. Any change rpg-ai makes to the wiki (a
#: person made, filled, moved; the clock; a sheet) starts them all over, in every worker (forget_turns).
#: - TURNS: one turn's world (the operator, 2026-11-22: "Context injection should be the same for every prompt in a
#:   turn"): the first build of a turn reads it, later builds of that turn reuse it.
#: - LORE: one turn's lore passages (the wiki's lore_search, once per turn).
#: - KNOWN, MATCHING: the party's known names and the records a text names, kept a short while (build91's profile: each
#:   of a round's decision routes rebuilt the same context, and these two reads were 2.7 s of a 7.8 s build).
#: - BUILDS: a chat's built context (AIChatManager._inputs) for a decision route, by what it was built from and the
#:   chat's state (build91's profile: 5-12 s each, about ten a turn).
READ_SECONDS = 60.0
TURN_SECONDS = 900.0
TURNS = SharedMemo("rpgai:turns", ttl=TURN_SECONDS)
LORE = SharedMemo("rpgai:lore", ttl=TURN_SECONDS)
KNOWN = SharedMemo("rpgai:known", ttl=READ_SECONDS)
MATCHING = SharedMemo("rpgai:matching", ttl=READ_SECONDS)
BUILDS = SharedMemo("rpgai:builds", ttl=READ_SECONDS)
MEMOS = (TURNS, LORE, KNOWN, MATCHING, BUILDS)


def memo_key(*parts: Any) -> str:
    """A shared key: the same in every worker for the same parts (never an object's id), and short."""
    return hashlib.sha256(repr(parts).encode()).hexdigest()


def forget_turns() -> None:
    """Every turn's world read again on its next build, in every worker: rpg-ai just changed the wiki."""
    for memo in MEMOS:
        memo.invalidate()


def lore_passages(
    model_registry: Any, requester_id: str, chat_id: str, turn: str | None, campaign_id: str | None, text: str
) -> list[dict[str, Any]] | None:
    """The turn's lore passages from the wiki's hybrid search (lore_search: named records first, then full
    text, trigram and vector ranks fused), once per turn and within the contract's budget; None without
    the ability. Its methods are logged, to see on prod whether vectors were used."""
    from zephyrex.lib.Logging import logger

    if not campaign_id or not text.strip():
        return []
    key = memo_key(requester_id, chat_id)
    cached = LORE.get(key)
    if turn is not None and cached is not None and cached[0] == turn:
        return list(cached[1])
    search = loaded_ability(model_registry, "rpg_core", "lore_search")
    if search is None:
        return None
    try:
        answer = _sync(
            search(
                model_registry,
                requester_id,
                campaign_id,
                text,
                k=int(WORLD_LORE["search_k"]),
                token_budget=int(WORLD_LORE["search_tokens"]),
            )
        )
    except HTTPException:
        return []
    passages = list(answer.get("passages") or []) if isinstance(answer, dict) else []
    logger.info(
        "lore_search %s: %s passages by %s",
        campaign_id,
        len(passages),
        answer.get("methods") if isinstance(answer, dict) else None,
    )
    if turn is not None:
        LORE.set(key, (turn, passages))
    return passages


def persons_for_turn(
    model_registry: Any, requester_id: str, chat_id: str, turn: str | None, campaign_id: str | None, ids: list[str]
) -> list[dict[str, Any]]:
    """persons_for, read once per turn (``turn``: the id of the person's line that started it)."""
    key = memo_key(requester_id, chat_id)
    cached = TURNS.get(key)
    if turn is not None and cached is not None and cached[0] == turn and cached[1] == tuple(ids):
        return list(cached[2])
    entities = persons_for(model_registry, requester_id, campaign_id, ids)
    if turn is not None:
        TURNS.set(key, (turn, tuple(ids), entities))
    return entities


def campaign_documents(model_registry: Any, requester_id: str, campaign_id: str | None) -> list[dict[str, Any]]:
    """A campaign's documents for the data bank (mapping item 4: journals, lore and each entry's whole
    text), through the wiki's campaign_documents ability; none without it or a campaign."""
    if campaign_id is None:
        return []
    read = loaded_ability(model_registry, "rpg_core", "campaign_documents")
    if read is None:
        return []
    try:
        rows = _sync(read(model_registry, requester_id, campaign_id))
    except HTTPException:
        return []
    if isinstance(rows, dict):
        rows = rows.get("campaign_documents")
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def open_hooks(model_registry: Any, requester_id: str, campaign_id: str | None) -> list[dict[str, str]]:
    """A campaign's open hooks, name and entry (the wiki's plot_state: those open now, contract
    campaign.open_hook_states), as the requester may read them; none without the ability or a campaign."""
    if not campaign_id:
        return []
    read = loaded_ability(model_registry, "rpg_core", "plot_state")
    if read is None:
        return []
    try:
        answer = _sync(read(model_registry, requester_id, campaign_id))
    except HTTPException:
        return []
    # A list of hooks, each with its state (wiki EXT_RPGCore.plot_state; description from wiki 584f958).
    rows = answer if isinstance(answer, list) else []
    return [
        {"name": str(row.get("name") or "").strip(), "description": str(row.get("description") or "").strip()}
        for row in rows
        if isinstance(row, dict)
        and row.get("state") in CONTRACT["campaign"]["open_hook_states"]
        and not row.get("resolved_at")
        and str(row.get("name") or "").strip()
    ]


async def test_options(model_registry: Any, requester_id: str, person_id: str) -> dict[str, Any] | None:
    """What a test can name for a character under the campaign's system pack (the VTT's test_options),
    or None without the VTT, a pack or access: the light dice style then."""
    read = loaded_ability(model_registry, "rpg_dice", "test_options")
    if read is None:
        return None
    try:
        options = await call_ability(read, requester_id, person_id)
    except HTTPException:
        return None
    return dict(options) if isinstance(options, dict) else None


async def _call(ability: Any, *args: Any, **kwargs: Any) -> Any:
    """An ability's answer, awaited when it's a coroutine; None when it refuses (an HTTPException)."""
    try:
        return await call_ability(ability, *args, **kwargs)
    except HTTPException:
        return None


async def advance_clock(
    model_registry: Any, requester_id: str, campaign_id: str, minutes: int, reason: str
) -> dict[str, Any] | None:
    """The wiki campaign's clock moved on (the GM's alone): {minutes, day, time}, or None when refused."""
    advance = loaded_ability(model_registry, "rpg_core", "advance_clock")
    if advance is None:
        return None
    forget_turns()
    clock = await _call(advance, model_registry, requester_id, campaign_id, minutes, reason=reason)
    return dict(clock) if isinstance(clock, dict) and "day" in clock and "time" in clock else None


async def move_person(model_registry: Any, requester_id: str, person_id: str, location_id: str, reason: str) -> bool:
    """A person moved to a real place: by the VTT's pilot_token when it's loaded (its token follows, and it
    sets the wiki location), else by the wiki's move_person (the GM's alone). False when refused."""
    moved, _scene = await move_person_to(model_registry, requester_id, person_id, location_id, reason)
    return moved


async def move_person_to(
    model_registry: Any, requester_id: str, person_id: str, location_id: str, reason: str
) -> tuple[bool, str | None]:
    """move_person, and the VTT scene their token landed on (pilot_token's scene_id), None without one."""
    forget_turns()
    pilot = loaded_ability(model_registry, "rpg_scene", "pilot_token")
    if pilot is not None:
        # With the VTT loaded its answer stands: a refusal is a refusal, never the wiki's move, which would change the
        # place without the map (VTT's map testing plan, 2026-11-25: the location moved while the token stayed).
        answer = await _call(pilot, requester_id, person_id, location_id=location_id)
        if answer is None:
            return False, None
        scene = answer.get("scene_id") if isinstance(answer, dict) else None
        return True, str(scene) if scene else None
    move = loaded_ability(model_registry, "rpg_core", "move_person")
    if move is None:
        return False, None
    return await _call(move, model_registry, requester_id, person_id, location_id, reason=reason) is not None, None


async def activate_scene(model_registry: Any, requester_id: str, scene_id: str) -> bool:
    """The VTT's scene made the campaign's current one (activate_scene, the GM's); False without it or refused."""
    activate = loaded_ability(model_registry, "rpg_scene", "activate_scene")
    if activate is None:
        return False
    forget_turns()
    return await _call(activate, requester_id, scene_id) is not None


async def ensure_person(
    model_registry: Any, requester_id: str, campaign_id: str, name: str, summary: str
) -> dict[str, Any] | None:
    """Someone the narrator voiced who isn't a person yet, made one (the wiki's ensure_person: a GM-only npc
    in the campaign, the same one if the name is already there); None without the ability or when refused."""
    ensure = loaded_ability(model_registry, "rpg_core", "ensure_person")
    if ensure is None:
        return None
    forget_turns()
    person = await _call(ensure, model_registry, requester_id, campaign_id, name, summary=summary)
    return dict(person) if isinstance(person, dict) and person.get("id") else None


async def ensure_location(
    model_registry: Any, requester_id: str, campaign_id: str, name: str, summary: str, parent_id: str | None
) -> dict[str, Any] | None:
    """A place the story took someone to that isn't a location yet, made one (the wiki's ensure_location, as
    ensure_person makes a speaker: the operator, 2026-12-13, "We need the same location creation logic as character
    creation"): the campaign's place of that name, or a new GM-only one inside ``parent_id``. None without the ability
    or when refused."""
    ensure = loaded_ability(model_registry, "rpg_core", "ensure_location")
    if ensure is None:
        return None
    forget_turns()
    place = await _call(ensure, model_registry, requester_id, campaign_id, name, summary=summary, parent_id=parent_id)
    return dict(place) if isinstance(place, dict) and place.get("id") else None


def campaign_framing(model_registry: Any, requester_id: str, campaign_id: str | None) -> dict[str, Any] | None:
    """A wiki campaign's own framing (description, Framing, GM notes as the requester may see them,
    setting, play styles; the scenario's when the playthrough's is empty), or None without the wiki's
    campaign_framing ability or a campaign."""
    if not campaign_id:
        return None
    read = loaded_ability(model_registry, "rpg_core", "campaign_framing")
    if read is None:
        return None
    answer = _sync(read(model_registry, requester_id, campaign_id))
    framing = answer.get("campaign_framing") if isinstance(answer, dict) else None
    return framing if isinstance(framing, dict) else None


async def update_person(
    model_registry: Any, requester_id: str, person_id: str, fields: dict[str, Any]
) -> dict[str, Any] | None:
    """A person filled in (the wiki's update_person: summary, entry, personality, motive, voice, picture),
    or None without the ability or when refused."""
    update = loaded_ability(model_registry, "rpg_core", "update_person")
    if update is None:
        return None
    forget_turns()
    done = await _call(update, model_registry, requester_id, person_id, fields)
    return dict(done) if isinstance(done, dict) else None


async def npc_sheet(
    model_registry: Any, requester_id: str, person_id: str, role: str, hint: str, option_id: str | None = None
) -> dict[str, Any] | None:
    """A new NPC's sheet from the VTT's compendium for the campaign's system (rpg_builder's npc_sheet):
    never a model's numbers. ``option_id`` names the block to build (npc_sheet_options); without it the
    VTT's closest match. None without the ability, or when the system has no blocks."""
    build = loaded_ability(model_registry, "rpg_builder", "npc_sheet")
    if build is None:
        return None
    forget_turns()
    extra = {"option_id": option_id} if option_id else {}
    built = await _call(build, requester_id, person_id, role, hint=hint, **extra)
    return dict(built) if isinstance(built, dict) else None


async def npc_sheet_options(model_registry: Any, requester_id: str, campaign_id: str | None) -> list[dict[str, Any]]:
    """What the campaign's pack can build an NPC from (rpg_builder's npc_sheet_options: stat blocks, each
    {id, name, level_or_cr, class, subclass, summary}); none without the ability or a pack."""
    options_of = loaded_ability(model_registry, "rpg_builder", "npc_sheet_options") if campaign_id else None
    if options_of is None:
        return []
    found = await _call(options_of, requester_id, campaign_id)
    options = found.get("options") if isinstance(found, dict) else None
    return [dict(one) for one in options or [] if isinstance(one, dict) and one.get("id") and one.get("name")]


async def character_sheet(model_registry: Any, requester_id: str, person_id: str) -> dict[str, Any] | None:
    """A person's sheet from the VTT (rpg_dice's character_sheet: system, gear, abilities), or None without
    the ability, a sheet, or the requester's access."""
    read = loaded_ability(model_registry, "rpg_dice", "character_sheet")
    if read is None:
        return None
    sheet = await _call(read, requester_id, person_id)
    return dict(sheet) if isinstance(sheet, dict) else None


async def scene_now(model_registry: Any, requester_id: str, campaign_id: str | None) -> dict[str, Any] | None:
    """The campaign's current scene from the VTT (current_scene: id, location_id, background_url…), or None."""
    scene_of = loaded_ability(model_registry, "rpg_scene", "current_scene") if campaign_id else None
    if scene_of is None:
        return None
    try:
        scene = await _call(scene_of, requester_id, campaign_id)
    except HTTPException:
        return None
    return dict(scene) if isinstance(scene, dict) and scene.get("id") else None


def seat_away(model_registry: Any, requester_id: str, seat_id: str, scene_place: Any) -> bool:
    """Whether the seat's character stands outside the scene's place: their wiki place known, the scene's too, and
    the scene's place not theirs nor one that holds it."""
    if not scene_place:
        return False
    seat = next(iter(world_entities_by_id(model_registry, requester_id, [seat_id])), None)
    at = (seat or {}).get("location_id")
    seen: set[str] = set()
    while at and str(at) not in seen:
        if str(at) == str(scene_place):
            return False
        seen.add(str(at))
        place = next(iter(world_entities_by_id(model_registry, requester_id, [str(at)])), None)
        at = (place or {}).get("parent_id")
    return bool(seen)


async def scene_people(
    model_registry: Any, requester_id: str, campaign_id: str | None, seat_id: str | None = None
) -> list[str] | None:
    """Who is present (the operator, 2026-11-23: "who is present is who is in the current scene"): the
    wiki persons with a token on the campaign's current VTT scene; None without the VTT, a scene or anyone
    on it, so presence falls back to places and the recent lines. Also None when the seat's character stands
    somewhere else (seat_away): a scene the seat left says nothing of who is with them (the operator's Missing Merchant,
    2026-12-13: Quentin left alone for the spice house, Halloway House's scene still current with Mira's token on it,
    and Mira shouted at him)."""
    tokens_of = loaded_ability(model_registry, "rpg_scene", "scene_tokens")
    scene = await scene_now(model_registry, requester_id, campaign_id) if tokens_of is not None else None
    if scene is None or tokens_of is None:
        return None
    if seat_id:
        away: bool = await asyncio.to_thread(seat_away, model_registry, requester_id, seat_id, scene.get("location_id"))
        if away:
            return None
    try:
        tokens = await _call(tokens_of, requester_id, str(scene["id"]))
    except HTTPException:
        return None
    if not isinstance(tokens, list):
        return None
    people = [str(token["entity_id"]) for token in tokens if isinstance(token, dict) and token.get("entity_id")]
    # A scene with no one linked on it isn't set up yet: presence falls back rather than empty the room.
    return people or None


async def record_sightings(
    model_registry: Any, requester_id: str, campaign_id: str | None, person_ids: Sequence[str], location_id: str | None
) -> bool:
    """Everyone on the party's scene seen there now (the wiki's record_sightings): where the party last saw each one is
    what the area map shows them at, and someone never seen is not shown (the operator, 2026-12-04: "True locations of
    npcs should never be shown on the area maps etc unless they are known"). False without the ability or a place."""
    recording = loaded_ability(model_registry, "rpg_core", "record_sightings")
    if recording is None or not campaign_id or not location_id or not person_ids:
        return False
    sightings = [{"person_id": str(one), "location_id": str(location_id)} for one in dict.fromkeys(person_ids)]
    try:
        await _call(recording, model_registry, requester_id, campaign_id, sightings=sightings)
    except HTTPException:
        return False
    return True


async def set_scene_background(model_registry: Any, requester_id: str, scene_id: str, link: str) -> bool:
    """A scene's map picture set (the VTT's set_scene_background, as the campaign's GM); False without it."""
    setting = loaded_ability(model_registry, "rpg_scene", "set_scene_background")
    if setting is None:
        return False
    try:
        await _call(setting, requester_id, scene_id, link)
    except HTTPException:
        return False
    return True


async def place_in_scene(
    model_registry: Any, requester_id: str, campaign_id: str | None, person_id: str, near_person_id: str | None
) -> dict[str, Any] | None:
    """A person put on the campaign's current scene beside ``near_person_id``'s token (the VTT's
    current_scene and place_person; their wiki location follows), or None without the VTT or a scene."""
    if not campaign_id:
        return None
    scene_of = loaded_ability(model_registry, "rpg_scene", "current_scene")
    place = loaded_ability(model_registry, "rpg_scene", "place_person")
    if scene_of is None or place is None:
        return None
    scene = await _call(scene_of, requester_id, campaign_id)
    if not isinstance(scene, dict) or not scene.get("id"):
        return None
    forget_turns()
    placed = await _call(place, requester_id, str(scene["id"]), person_id, near_person_id=near_person_id)
    return dict(placed) if isinstance(placed, dict) else None
