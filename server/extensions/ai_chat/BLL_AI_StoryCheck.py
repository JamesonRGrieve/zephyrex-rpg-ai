# SPDX-License-Identifier: AGPL-3.0-or-later
"""Story checks over the API (StoryChecks.py holds the rules; the operator, 2026-11-28).

``POST /v1/story_check`` ``{"story_check": {"chat_id", "line_id", "round"}}``: the line's checks are read from the
game's records (the speaker's sheet, the fight, the scene and clock, the latest rolls, the chat's objectives, the
scenario's clues, secrets and tone, who is here and who isn't), put to the person's decision model in one call, and
answered with the problems (for the page: an AI line is written once more with the problem named, the person's own line
gets a notice) and the events. The events the records can follow are applied here: the clock moves on, an objective is
settled, a clue is marked revealed, an attitude shifts, someone arrives on the scene, an item is spent or picked up
(where the VTT has those abilities); the page acts on the rest (a test for the surroundings in a fight, a stalled
scene's nudge, the quiet player's turn, a scene's end). No decision model: nothing is checked.
"""

from __future__ import annotations

import asyncio
import re
from types import SimpleNamespace
from typing import Any, ClassVar

from pydantic import BaseModel as PlainModel
from pydantic import Field
from zephyrex.lib.CustomRoute import ExposeIn, custom_route
from zephyrex.lib.Logging import logger
from zephyrex.logic.AbstractLogicManager import AbstractBLLManager
from zephyrex.pydantic2.fastapi import AuthType, RouterMixin, RouteType

#: A stance toward the party, coldest first (contract combat_turn.stance_of's words): warmer or colder is one step.
STANCES = ["hostile", "wary", "neutral", "friendly", "devoted"]


def place_now(place: str | None, story: list[str]) -> str | None:
    """The place the checks hold the line to, only while the story still names it in its latest lines (the operator's
    Missing Merchant, 2026-12-13: the narration walked the party to a tavern the world didn't have, and every line after
    was read against Halloway House): a place the story has left unnamed for longer is no one's to contradict."""
    from zephyrex.extensions.ai_chat.MapStep import names_place  # type: ignore[import-not-found]
    from zephyrex.extensions.ai_chat.StoryChecks import STORY  # type: ignore[import-not-found]

    if not place:
        return None
    window = int(STORY["place_window"])
    return place if names_place(" ".join(story[-window:]), place) else None


def seat_place_name(world: list[dict[str, Any]], playing_id: str | None) -> str | None:
    """The name of the wiki location the seat's person is at, or None."""
    seat = next((one for one in world if playing_id and str(one.get("id")) == str(playing_id)), None)
    at = (seat or {}).get("location_id")
    place = next((one for one in world if at and one.get("kind") == "location" and str(one.get("id")) == str(at)), None)
    return str(place["name"]) if place is not None and not place.get("deleted") and place.get("name") else None


class StoryCheckRequest(PlainModel):
    chat_id: str
    line_id: str
    round: int = Field(0, ge=0, description="The page's round count, for the flow checks (stall, spotlight)")


class StoryCheckEnvelope(PlainModel):
    story_check: StoryCheckRequest


class StoryCheckResult(PlainModel):
    checked: bool
    #: Each {check, reason}: the line contradicts the game.
    problems: list[dict[str, Any]] = Field(default_factory=list)
    #: Each {check, ...}: what the story did that the records follow, with ``applied`` where it was applied here.
    events: list[dict[str, Any]] = Field(default_factory=list)


class StoryCheckResultEnvelope(PlainModel):
    story_check: StoryCheckResult


class StoryCarryRequest(PlainModel):
    chat_id: str
    line_id: str
    #: Who the line's speaker is, as the page shows them: only the decider's question's wording.
    speaker_name: str = Field("", max_length=120)
    #: The kind the inventory check named (its problem's item.id); given only while find_items still ranks it for
    #: the line. Without it the decider chooses among them.
    item_id: str = ""


class StoryCarryEnvelope(PlainModel):
    story_carry: StoryCarryRequest


class StoryCarryResult(PlainModel):
    #: The kind of item now theirs, by the campaign's own records; empty when none was given.
    name: str = ""
    id: str = ""
    applied: bool = False


class StoryCarryResultEnvelope(PlainModel):
    story_carry: StoryCarryResult


def _resource(entries: list[dict[str, Any]], wanted: str) -> float | None:
    """A sheet resource's value by its slug or name (hit points, wounds): the current one, or the maximum."""
    for entry in entries:
        label = f"{entry.get('slug') or ''} {entry.get('name') or ''}".lower()
        if not re.search(r"\b(hp|hit[ _-]?points?|wounds?)\b", label):
            continue
        is_max = re.search(r"\bmax", label) is not None
        if (wanted == "max") == is_max and isinstance(entry.get("value"), (int, float)):
            return float(entry["value"])
    return None


def sheet_facts(sheet: Any, combat: Any = None) -> dict[str, Any] | None:
    """What the checks read of a sheet: hit points (the fight's when there is one), conditions and what they carry."""
    if not isinstance(sheet, dict) and not isinstance(combat, dict):
        return None
    sheet = sheet if isinstance(sheet, dict) else {}
    combat = combat if isinstance(combat, dict) else {}
    # The sheet's state (VTT 3a8444d: hit points carried between fights, conditions), else its resources.
    state = sheet.get("state") if isinstance(sheet.get("state"), dict) else {}
    resources = [dict(one) for one in sheet.get("resources") or [] if isinstance(one, dict)]

    def number(*values: Any) -> float | None:
        return next((float(value) for value in values if isinstance(value, (int, float))), None)

    hp = number(combat.get("hp"), state.get("hp"), _resource(resources, "current"))
    top = number(combat.get("hp_max"), state.get("hp_max"), _resource(resources, "max"))
    gear = [
        {"id": str(one.get("id") or ""), "name": str(one.get("name") or "")}
        for one in sheet.get("gear") or []
        if isinstance(one, dict) and str(one.get("name") or "").strip()
    ]
    conditions = [str(one) for one in state.get("conditions") or sheet.get("conditions") or [] if str(one).strip()]
    return {"hp": hp, "hp_max": top, "conditions": conditions, "gear": gear}


def fight_hp(encounter: Any, person_id: str | None) -> dict[str, Any] | None:
    """A combatant's hit points as the fight holds them ({hp, hp_max}), from the VTT's current_encounter; None when
    they aren't in it."""
    if not isinstance(encounter, dict) or not person_id:
        return None
    return next(
        (
            {"hp": one.get("hp"), "hp_max": one.get("hp_max")}
            for one in encounter.get("combatants") or []
            if isinstance(one, dict) and str(one.get("person_id") or "") == str(person_id)
        ),
        None,
    )


def shifted(current: str, change: str) -> str:
    """One step warmer or colder along STANCES; an unknown stance counts as neutral."""
    at = STANCES.index(current) if current in STANCES else STANCES.index("neutral")
    step = 1 if change == "warmer" else -1
    return STANCES[max(0, min(len(STANCES) - 1, at + step))]


class StoryCheckManager(AbstractBLLManager[Any], RouterMixin):
    """Custom routes only (an action manager): a check reads records of other managers."""

    prefix: ClassVar[str | None] = "/v1/story_check"
    tags: ClassVar[list[str] | None] = ["AI Chat"]
    auth_type: ClassVar[AuthType] = AuthType.JWT
    routes_to_register: ClassVar[list[RouteType] | None] = []

    @custom_route(
        method="POST",
        path="",
        input_model=StoryCheckEnvelope,
        output_model=StoryCheckResultEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="A story line checked against the game's records: problems to fix, and events the records follow",
    )
    async def check_route(self, body: Any) -> StoryCheckResultEnvelope:
        from zephyrex.extensions.AbstractExtensionProvider import loaded_ability
        from zephyrex.extensions.ai_campaign.BLL_AI_Campaign import (  # type: ignore[import-not-found]
            CampaignFrameManager,
        )
        from zephyrex.extensions.ai_chat.Abilities import call_ability  # type: ignore[import-not-found]
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import (  # type: ignore[import-not-found]
            AIChatManager,
            ChatManager,
            ChatMessageManager,
            GenerateRequest,
            shown_text,
            wiki_campaign_for,
        )
        from zephyrex.extensions.ai_chat.BLL_AI_Session import play_context  # type: ignore[import-not-found]
        from zephyrex.extensions.ai_chat.ItemFinds import (  # type: ignore[import-not-found]
            opening_person,
            reaches_for,
        )
        from zephyrex.extensions.ai_chat.StoryChecks import (
            STORY,
            applicable,
            clue_lines,
            item_in_line,
            item_reason,
            round_rolls,
            spoken_entrance,
            story_questions,
            story_state,
            story_verdicts,
            tone_of,
            voice_problem,
            voice_question,
        )
        from zephyrex.extensions.ai_chat.WikiReads import (  # type: ignore[import-not-found]
            advance_clock,
            campaign_documents,
            place_in_scene,
            scene_now,
            scene_people,
        )

        envelope = body if isinstance(body, StoryCheckEnvelope) else StoryCheckEnvelope.model_validate(body)
        asked = envelope.story_check
        requester = str(self.requester.id)

        def manager(cls: Any) -> Any:
            return cls(requester_id=requester, model_registry=self.model_registry)

        async def ability(found: Any, *args: Any, **kwargs: Any) -> Any:
            """An ability's answer (each named where it's loaded, so contract/backends.json lists it); None when not
            offered or refuses (not the GM's, no sheet)."""
            if found is None:
                return None
            try:
                return await call_ability(found, *args, **kwargs)
            except Exception as error:
                # Logged, never silent (build85's suite: eight checks never asked, and nothing said whether a read had
                # failed or found nothing); a refusal (not the GM's, no sheet) still reads as nothing to check.
                name = getattr(found, "__name__", found)
                logger.info(f"story check: {name} answered {type(error).__name__}: {error}")
                return None

        # The VTT's abilities the checks read and apply (rest, items: where the VTT offers them), and the wiki's for
        # where an item is and who carries it (wiki 13ceb82: the VTT's take and use apply the rules, the wiki's only
        # move or spend it), and an attitude written back.
        encounter_of = loaded_ability(self.model_registry, "rpg_combat", "current_encounter")
        sheet_of = loaded_ability(self.model_registry, "rpg_dice", "character_sheet")
        tests_of = loaded_ability(self.model_registry, "rpg_dice", "test_options")
        items_of = loaded_ability(self.model_registry, "rpg_scene", "items_here")
        rest_of = loaded_ability(self.model_registry, "rpg_combat", "rest")
        use_item = loaded_ability(self.model_registry, "rpg_combat", "use_item")
        items_at = loaded_ability(self.model_registry, "rpg_core", "items_at")
        wiki_take = loaded_ability(self.model_registry, "rpg_core", "take_item")
        wiki_spend = loaded_ability(self.model_registry, "rpg_core", "spend_item")
        set_attitude = loaded_ability(self.model_registry, "rpg_core", "set_attitude")
        # Something taken that the records don't hold (ItemFinds.py): the wiki's kind, the VTT's luck, the wiki's give.
        find_items = loaded_ability(self.model_registry, "rpg_core", "find_items")
        give_item = loaded_ability(self.model_registry, "rpg_core", "give_item")
        roll_chance = loaded_ability(self.model_registry, "rpg_dice", "roll_chance")
        nothing = StoryCheckResultEnvelope(story_check=StoryCheckResult(checked=False))
        chats = manager(AIChatManager)
        if chats._decider() is None:
            return nothing
        chat = manager(ChatManager).get(id=asked.chat_id)
        line = manager(ChatMessageManager).get(id=asked.line_id)
        if str(line.chat_id) != asked.chat_id:
            return nothing
        playing_id, _marks = await asyncio.to_thread(play_context, requester, self.model_registry, chat.id)
        _assembled, _request, _sampler, _active, context = chats._inputs(
            GenerateRequest(chat_id=chat.id, leaf_id=line.id, mode="narrate"), save_timers=False
        )
        world = [dict(one) for one in context.get("world") or []]
        persons = {
            str(one["id"]): one
            for one in world
            if one.get("kind") == "person" and not one.get("deleted") and not one.get("canon")
        }
        speaker_id = str(line.speaker_character_id) if line.speaker_character_id else None
        narration = speaker_id is None and line.role != "user"
        own = line.role == "user" or (speaker_id is not None and speaker_id == playing_id)
        speaker_name = (
            "The GM" if narration else str((persons.get(speaker_id or "") or {}).get("name") or "A character")
        )
        wiki = wiki_campaign_for(manager(CampaignFrameManager), chat.campaign_id)

        # The fight, and the speaker's sheet and tests (in a fight, the fight's own hit points).
        encounter = await ability(encounter_of, requester, wiki) if wiki else None
        in_combat = isinstance(encounter, dict) and encounter.get("status") == "running"
        sheet = await ability(sheet_of, requester, speaker_id) if speaker_id else None
        # The speaker's hit points in the fight, from the fight itself (Zephyrex VTT f2b3600: current_encounter's
        # combatants carry hp and hp_max). Their combat options, read here for those two numbers alone, doubled the
        # VTT's slowest read on every narrated combat line (probe198, 2026-12-13: 7.7 s a call in the Lantern fight).
        combat = fight_hp(encounter, speaker_id) if in_combat and speaker_id else None
        tests_raw = await ability(tests_of, requester, speaker_id) if in_combat and speaker_id else None
        tests = [
            {"id": str(one.get("slug")), "name": str(one.get("name"))}
            for one in (tests_raw or {}).get("skills") or []
            if isinstance(one, dict) and one.get("slug") and one.get("name")
        ]

        # The scene: its name, who is on it and who isn't, and what lies there.
        scene = await scene_now(self.model_registry, requester, wiki) if wiki else None
        here_ids = set(await scene_people(self.model_registry, requester, wiki, playing_id) or []) if wiki else set()
        present = [{"id": pid, "name": str(persons[pid].get("name"))} for pid in here_ids if pid in persons]
        off_scene = [
            {"id": pid, "name": str(one.get("name"))}
            for pid, one in persons.items()
            if pid not in here_ids and pid != playing_id and one.get("name")
        ]
        # A cast member off the scene whose line the story saved is on it now (StoryChecks.spoken_entrance).
        entered = spoken_entrance(speaker_id, own, off_scene) if wiki else None
        if entered is not None and await place_in_scene(self.model_registry, requester, wiki, entered, playing_id):
            here_ids.add(entered)
            present.append({"id": entered, "name": str(persons[entered].get("name"))})
            off_scene = [one for one in off_scene if one["id"] != entered]
        # What lies here: the VTT's scene (its map spots too), else the wiki's place the scene shows.
        items_here_raw = await ability(items_of, requester, str(scene["id"])) if isinstance(scene, dict) else None
        if items_here_raw is None and isinstance(scene, dict) and scene.get("location_id"):
            items_here_raw = await ability(items_at, self.model_registry, requester, str(scene["location_id"]))
        items_here = [
            {
                "id": str(one.get("id") or one.get("item_instance_id")),
                "name": str(one.get("name")),
                # Whose it is, where the read says (theft: contract story_checks.$theft).
                "owner_id": str(one.get("owner_person_id") or "") or None,
                # Or a faction's (wiki rpg_core 025): never both.
                "faction_id": str(one.get("owner_faction_id") or "") or None,
                "owner": str(one.get("owner_name") or "") or None,
            }
            for one in (items_here_raw or {}).get("items") or []
            if isinstance(one, dict) and (one.get("id") or one.get("item_instance_id")) and one.get("name")
        ]

        # The story so far: the latest rolls' outcomes and the last lines, from the branch the line ends.
        history = [one for one in context.get("history") or [] if not one.get("hidden")]
        rolls = round_rolls(history, playing_id, int(STORY["recent_rolls"]))
        persona = context.get("persona") or {}
        actor = str(persona.get("name") or "The player") if isinstance(persona, dict) else "The player"

        def said_by(turn: dict[str, Any]) -> str:
            who = turn.get("speaker_character_id")
            if who:
                return str((persons.get(str(who)) or {}).get("name") or "A character")
            return actor if turn.get("role") == "user" else "The GM"

        recent = [
            f"{said_by(one)}: {str(one['content']).strip()}"
            for one in history
            if one.get("channel") in ("ic", None) and str(one.get("content") or "").strip()
        ]

        # The scenario: its documents' clues (less those already revealed), the GM's secrets and its tone.
        documents = (await asyncio.to_thread(campaign_documents, self.model_registry, requester, wiki)) if wiki else []
        state: dict[str, Any] = dict(getattr(chat, "story_state", None) or {})
        revealed = set(state.get("clues") or [])
        clues = [{"id": clue, "name": clue} for clue in clue_lines(documents) if clue not in revealed]
        secrets = [
            sentence.strip()
            for document in documents
            if re.search(r"\b(gm|secret|truth)\b", str(document.get("title") or ""), re.IGNORECASE)
            for sentence in re.split(r"(?<=[.!?])\s+", str(document.get("text") or ""))
            if len(sentence.strip()) > 20
        ][:8]
        objectives = [
            {"id": str(index), "name": str(one.get("text") or "")}
            for index, one in enumerate(chat.objectives or [])
            if isinstance(one, dict) and not one.get("done") and str(one.get("text") or "").strip()
        ]

        ctx: dict[str, Any] = {
            "line": shown_text(line),
            "speaker_id": speaker_id,
            "speaker_name": speaker_name,
            "role": "person" if own else "ai",
            "narration": narration,
            "sheet": sheet_facts(sheet, combat),
            "in_combat": in_combat,
            # Who the VTT still has fighting: a line may not end them (the standing check).
            "standing": [
                {"id": str(one.get("person_id") or one.get("id") or ""), "name": str(one["name"])}
                for one in ((encounter or {}).get("combatants") or [] if in_combat else [])
                if isinstance(one, dict) and one.get("name") and not one.get("is_defeated")
            ],
            "tests": tests,
            "items_here": items_here,
            "clock": None,
            # Where the seat is, by the wiki (the map step moves them, and makes a place the story names), before the
            # VTT's scene, which a move to a place with no map leaves behind (the operator's Missing Merchant,
            # 2026-12-13: the party in a tavern, every line checked against Halloway House).
            "place": place_now(
                seat_place_name(world, playing_id) or ((scene or {}).get("name") if isinstance(scene, dict) else None),
                [*recent, shown_text(line)],
            ),
            "rolls": rolls,
            "recent": recent,
            "objectives": objectives,
            "clues": clues,
            "secrets": secrets,
            "tone": tone_of(documents),
            "off_scene": off_scene,
            "present": present,
            "round": asked.round,
            "flow": asked.round > 0,
        }
        keys = applicable(ctx)
        # A line that takes something may take what the records don't hold (ItemFinds.py), even with no check to ask.
        # The taker: the speaker, or from the GM seat the person the narrated line opens on (ItemFinds.opening_person).
        taker: tuple[str, str] | None = (speaker_id, speaker_name) if speaker_id else None
        if taker is None and narration:
            taker = opening_person(str(ctx["line"]), persons)
        reaching = bool(taker and wiki and reaches_for(str(ctx["line"])))
        if not keys and not reaching and voice_question(ctx) is None:
            return StoryCheckResultEnvelope(story_check=StoryCheckResult(checked=True))
        # Kept against the line, so the page shows the call under it with the others (BLL_AI_Review.py).
        about = SimpleNamespace(chat_id=chat.id, message_id=line.id)
        found: dict[str, list[dict[str, Any]]] = {"problems": [], "events": []}
        if keys:
            answers = await chats._decide("story_check", about, story_state(ctx, keys), story_questions(keys, ctx))
            if answers is None:
                return nothing
            found = story_verdicts(answers, keys, ctx)
        # Whose words the line is, asked apart: a turn's speaker is fixed, so a line in someone else's voice is caught
        # only here (the operator, 2026-12-13: Mira's stance saved as the Barkeep's line).
        voiced = voice_question(ctx)
        if voiced is not None:
            heard = await chats._decide("story_check: voice", about, voiced[0], voiced[1])
            other = voice_problem(heard, ctx)
            if other is not None:
                found = {**found, "problems": [*found["problems"], other]}
        for problem in found["problems"]:
            # The thing they don't carry, named (the operator, 2026-12-11): a campaign kind of item the line means.
            if problem["check"] == "inventory" and speaker_id and wiki:
                named = await self._line_item(chats, about, ctx, requester, wiki, ability, find_items)
                if named is not None:
                    problem["reason"] = item_reason(ctx, str(named["name"]))
                    problem["item"] = {"id": str(named["id"]), "name": str(named["name"])}
            # No campaign kind matched (or no campaign): still named, in the line's own words (the operator,
            # 2026-12-13: the warning "still doesn't say what the item is"); nothing to add to the inventory then.
            if problem["check"] == "inventory" and "item" not in problem:
                said = item_in_line(str(ctx["line"]))
                if said is not None:
                    problem["reason"] = item_reason(ctx, said)

        # What the records can follow, applied here (the GM's own campaign; a refusal leaves it unapplied).
        changes: dict[str, Any] = {}
        events: list[dict[str, Any]] = []
        for event in found["events"]:
            check = event["check"]
            applied = False
            if check == "time_passing" and wiki:
                applied = await advance_clock(self.model_registry, requester, wiki, int(event["minutes"]), "the story")
                applied = applied is not None
                if event.get("rest") and in_combat is False:
                    # The pack's own rest kinds (srd-5e: short, long); refused while a fight runs.
                    kind = "long" if "long" in str(event["rest"]) else "short"
                    rested = await ability(rest_of, requester, wiki, sorted(here_ids), kind)
                    event = {**event, "rested": rested is not None}
            elif check == "dispositions":
                regard = dict(changes.get("dispositions") or getattr(chat, "dispositions", None) or {})
                mine = dict(regard.get(event["person_id"]) or {})
                now = str(mine.get("party") or "neutral").split(":")[0].strip().lower()
                mine["party"] = shifted(now, str(event["change"]))
                regard[event["person_id"]] = mine
                changes["dispositions"] = regard
                event = {**event, "stance": mine["party"]}
                applied = True
                # The wiki's record follows too, so its current attitude (the fight's sides read it) agrees.
                await ability(set_attitude, self.model_registry, requester, event["person_id"], "party", mine["party"])
            elif check == "threads" and "id" in event:
                kept = [dict(one) for one in (changes.get("objectives") or chat.objectives or [])]
                index = int(event["id"])
                if 0 <= index < len(kept):
                    kept[index]["done"] = True
                    changes["objectives"] = kept
                    applied = True
            elif check == "clues":
                state["clues"] = [*(state.get("clues") or []), event["name"]]
                changes["story_state"] = state
                applied = True
            elif check == "entrances" and "id" in event:
                placed = await place_in_scene(self.model_registry, requester, wiki, event["id"], playing_id)
                applied = placed is not None
            elif check == "item_use" and speaker_id and "id" in event:
                # The VTT's use applies the rules' effect (a potion's healing) and spends a consumable; anything else it
                # refuses (VTT 3a8444d: "narrate it, or test it"), and that refusal stands: the wiki's spend is only for
                # a VTT without use_item, never a way round it (a rope used is not a rope spent).
                if use_item is not None:
                    used = await ability(use_item, requester, speaker_id, event["id"])
                    if isinstance(used, dict) and isinstance(used.get("effect"), dict):
                        event = {**event, "healing": used["effect"].get("healing")}
                else:
                    used = await ability(wiki_spend, self.model_registry, requester, speaker_id, event["id"])
                    event = {**event, "effect_applied": False} if used is not None else event
                applied = used is not None
            elif check == "pickup" and speaker_id and "id" in event:
                # Who carries what is the wiki's (VTT 3a8444d: the map follows on its own).
                taken = await ability(wiki_take, self.model_registry, requester, speaker_id, event["id"])
                applied = taken is not None
                # Theft (contract story_checks.$theft): the item stays its owner's; another person's is stolen.
                lying = next((one for one in items_here if one["id"] == str(event["id"])), None) or {}
                owner_id = (lying.get("owner_id") or (taken or {}).get("owner_person_id")) if applied else None
                faction_id = (lying.get("faction_id") or (taken or {}).get("owner_faction_id")) if applied else None
                if (owner_id and str(owner_id) != speaker_id) or (faction_id and not owner_id):
                    owner_name = (
                        lying.get("owner")
                        or str((taken or {}).get("owner_name") or "")
                        or str((persons.get(str(owner_id or "")) or {}).get("name") or "someone")
                    )
                    # A faction's item: no one person to see it here, so it counts unseen until the story says.
                    seen = bool(owner_id) and str(owner_id) in here_ids
                    if seen:
                        regard = dict(changes.get("dispositions") or getattr(chat, "dispositions", None) or {})
                        mine = dict(regard.get(str(owner_id)) or {})
                        now = str(mine.get("party") or "neutral").split(":")[0].strip().lower()
                        mine["party"] = shifted(now, "colder")
                        regard[str(owner_id)] = mine
                        changes["dispositions"] = regard
                        await ability(
                            set_attitude, self.model_registry, requester, str(owner_id), "party", mine["party"]
                        )
                    theft = {
                        "thief": speaker_name,
                        "item": str(event.get("name") or lying.get("name") or ""),
                        "owner": owner_name,
                        "seen": seen,
                    }
                    state["thefts"] = [*(state.get("thefts") or []), theft]
                    changes["story_state"] = state
                    event = {**event, "theft": True, "owner": owner_name, "seen": seen}
            elif check == "environment" and speaker_id and "id" in event:
                event = {**event, "person_id": speaker_id}
            elif check == "spotlight" and "id" in event:
                event = {**event, "person_id": event["id"]}
            events.append({**event, "applied": applied})
        if reaching and taker and wiki and not any(one["check"] == "pickup" for one in events):
            # Nothing lying here was taken: whether what the line reaches for would be here at all (the operator,
            # 2026-12-03: a tankard on a bar's table is there, coins left on it need luck, the Eye of Vecna is not).
            taker_id, taker_name = taker
            events.append(
                await self._found_item(
                    chats,
                    about,
                    {**ctx, "speaker_id": taker_id, "speaker_name": taker_name},
                    requester,
                    wiki,
                    taker_id,
                    ability,
                    find_items,
                    give_item,
                    roll_chance,
                )
            )
        if changes:
            manager(ChatManager).update_trusted(chat.id, **changes)
        return StoryCheckResultEnvelope(
            story_check=StoryCheckResult(checked=True, problems=found["problems"], events=events)
        )

    @custom_route(
        method="POST",
        path="/carry",
        input_model=StoryCarryEnvelope,
        output_model=StoryCarryResultEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="What a flagged line has its speaker bring out, made theirs: the inventory check's Add to inventory",
    )
    async def carry_route(self, body: Any) -> StoryCarryResultEnvelope:
        """The inventory check's other answer (the operator, 2026-12-11: "There should be an option for add to
        inventory"): the line was right and the records short, so the thing the line has its speaker bring out
        becomes theirs. The kind is one of the campaign's own items that find_items ranks for the line, the decider
        choosing among them or none (never one a model names), then the wiki's give_item, as a found item is."""
        from zephyrex.extensions.AbstractExtensionProvider import loaded_ability
        from zephyrex.extensions.ai_campaign.BLL_AI_Campaign import (
            CampaignFrameManager,
        )
        from zephyrex.extensions.ai_chat.Abilities import call_ability
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import (
            AIChatManager,
            ChatManager,
            ChatMessageManager,
            shown_text,
            wiki_campaign_for,
        )

        envelope = body if isinstance(body, StoryCarryEnvelope) else StoryCarryEnvelope.model_validate(body)
        asked = envelope.story_carry
        requester = str(self.requester.id)
        nothing = StoryCarryResultEnvelope(story_carry=StoryCarryResult())

        def manager(cls: Any) -> Any:
            return cls(requester_id=requester, model_registry=self.model_registry)

        chats = manager(AIChatManager)
        if chats._decider() is None:
            return nothing
        chat = manager(ChatManager).get(id=asked.chat_id)
        line = manager(ChatMessageManager).get(id=asked.line_id)
        speaker_id = str(line.speaker_character_id) if line.speaker_character_id else None
        wiki = wiki_campaign_for(manager(CampaignFrameManager), chat.campaign_id)
        find_items = loaded_ability(self.model_registry, "rpg_core", "find_items")
        give_item = loaded_ability(self.model_registry, "rpg_core", "give_item")
        if str(line.chat_id) != asked.chat_id or not speaker_id or not wiki or find_items is None or give_item is None:
            return nothing
        ctx = {"line": shown_text(line), "speaker_id": speaker_id, "speaker_name": asked.speaker_name.strip() or "They"}

        async def ability(found: Any, *args: Any, **kwargs: Any) -> Any:
            try:
                return await call_ability(found, *args, **kwargs)
            except Exception as error:
                logger.info(
                    f"story carry: {getattr(found, '__name__', found)} answered {type(error).__name__}: {error}"
                )
                return None

        about = SimpleNamespace(chat_id=chat.id, message_id=line.id)
        kind = await self._line_item(chats, about, ctx, requester, wiki, ability, find_items, asked.item_id)
        if kind is None:
            return nothing
        try:
            given = await call_ability(give_item, self.model_registry, requester, speaker_id, str(kind["id"]), 1)
        except Exception as error:
            logger.info(f"story carry: give_item answered {type(error).__name__}: {error}")
            given = None
        return StoryCarryResultEnvelope(
            story_carry=StoryCarryResult(
                name=str(kind.get("name") or ""), id=str(kind["id"]), applied=given is not None
            )
        )

    async def _line_item(
        self,
        chats: Any,
        about: Any,
        ctx: dict[str, Any],
        requester: str,
        wiki: str,
        ability: Any,
        find_items: Any,
        item_id: str = "",
    ) -> dict[str, Any] | None:
        """The campaign's kind of item a line means: find_items' ranking for the line (never one a model names), then
        the one ``item_id`` names among them, or the decider's choice among them or none."""
        from zephyrex.extensions.ai_chat.ItemFinds import (
            item_state,
            kind_of,
            kind_question,
        )

        kinds = await ability(find_items, self.model_registry, requester, wiki, str(ctx["line"]), 8)
        rows = [one for one in (kinds or {}).get("items") or [] if isinstance(one, dict) and one.get("id")]
        if item_id:
            return next((dict(one) for one in rows if str(one["id"]) == item_id), None)
        if not rows:
            return None
        meant = await chats._decide("Item: kind", about, item_state(ctx), kind_question(ctx, rows))
        chosen = kind_of((meant or {}).get("kind"), rows)
        return dict(chosen) if isinstance(chosen, dict) else None

    async def _found_item(
        self,
        chats: Any,
        about: Any,
        ctx: dict[str, Any],
        requester: str,
        wiki: str,
        speaker_id: str,
        ability: Any,
        find_items: Any,
        give_item: Any,
        roll_chance: Any,
    ) -> dict[str, Any]:
        """Something the line takes that the records don't hold (ItemFinds.py): here, here only with luck (how likely,
        then the VTT's roll), or not here. Found, the wiki's item kind the line means is the person's (give_item).
        The event is {check: item_find, verdict, chance?, roll_text?, lucky?, name?, applied}."""
        from zephyrex.extensions.ai_chat.ItemFinds import (
            absent_note,
            chance_of,
            here_question,
            item_state,
            kind_of,
            kind_question,
            luck_label,
            luck_question,
            verdict,
        )

        state = item_state(ctx)
        asked = await chats._decide("Item: here", about, state, here_question(ctx))
        judged = verdict((asked or {}).get("here"))
        event: dict[str, Any] = {"check": "item_find", "verdict": judged, "applied": False}
        if judged is None:
            return event
        if judged == "absent":
            return {**event, "note": absent_note(ctx)}
        if judged == "luck":
            odds = await chats._decide("Item: luck", about, state, luck_question(ctx))
            chance = chance_of((odds or {}).get("luck"))
            if chance is None:
                return event
            # The luck is the VTT's roll (mechanics are never a model's); a VTT without roll_chance rolls nothing.
            rolled = await ability(roll_chance, requester, wiki, chance, luck_label(ctx), speaker_id)
            if not isinstance(rolled, dict):
                return {**event, "chance": chance}
            lucky = bool(rolled.get("success"))
            event = {**event, "chance": chance, "roll_text": str(rolled.get("text") or ""), "lucky": lucky}
            if not rolled.get("success"):
                return event
        # Here: the kind of item the line means, from what the campaign can see (never one a model names), then theirs.
        kinds = await ability(find_items, self.model_registry, requester, wiki, str(ctx["line"]), 8)
        rows = [one for one in (kinds or {}).get("items") or [] if isinstance(one, dict) and one.get("id")]
        if not rows:
            return event
        # Which of them the line means, by the decider among them or none (find_items ranks a shared word too).
        meant = await chats._decide("Item: kind", about, state, kind_question(ctx, rows))
        kind = kind_of((meant or {}).get("kind"), rows)
        if kind is None:
            return event
        given = await ability(give_item, self.model_registry, requester, speaker_id, str(kind["id"]), 1)
        return {**event, "name": str(kind.get("name") or ""), "id": str(kind["id"]), "applied": given is not None}
