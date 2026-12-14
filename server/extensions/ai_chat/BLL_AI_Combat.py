# SPDX-License-Identifier: AGPL-3.0-or-later
"""An AI-run combatant's turn over the API (contract combat_turn; CombatTurn.py holds the rules).

``POST /v1/ai_chat/combat_turn`` ``{"combat_turn": {"chat_id", "encounter_id", "person_id"}}``: the VTT's
combat_options for that combatant, its questions (which action, whom it aims at) put to the decision
models in parallel and filed under the chat, then the picks resolved by the VTT's take_combat_action with
its own rolls, then the VTT's next_turn. A combatant off its turn does nothing; one with no action left
or whose decision is to hold passes the turn. With ``line_id`` it is the person's own turn: their line is
read for which of the VTT's options it describes, and that one is taken (the VTT rolls).

``POST /v1/ai_chat/combat_check`` ``{"combat_check": {"chat_id", "leaf_id"}}``: whether the story's latest
line starts a fight (the decision model), and if so the VTT's encounter for everyone on the scene (or the
one already in setup), its initiative rolled and round 1 begun (live run 4: "Roll initiative!" had opened
nothing). A fight the VTT couldn't start answers started=false with the VTT's reason, and an encounter
made just for it is ended.
"""

from __future__ import annotations

import asyncio
import inspect
import re
import time
from collections.abc import Mapping, Sequence
from typing import Any, ClassVar

from fastapi import HTTPException
from pydantic import BaseModel as PlainModel
from pydantic import Field
from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Abilities import call_ability  # type: ignore[import-not-found]
from zephyrex.lib.CustomRoute import ExposeIn, custom_route
from zephyrex.lib.SharedMemo import SharedMemo
from zephyrex.logic.AbstractLogicManager import AbstractBLLManager
from zephyrex.pydantic2.fastapi import AuthType, RouterMixin, RouteType

#: How many story lines the fight question reads (contract combat_turn.start_lines).
COMBAT_START_LINES: int = int(CONTRACT["combat_turn"]["start_lines"])


def start_state(rows: Sequence[Any], line: Any, count: int | None = None) -> str:
    """What the fight question reads: the story lines leading up to ``line`` along its branch, the latest last, one per
    line (the operator, 2026-11-25: "Garrow Blackthorn cuts in sharply." alone was read as a blade)."""
    from zephyrex.extensions.ai_chat.BLL_AI_Chat import shown_text  # type: ignore[import-not-found]
    from zephyrex.extensions.ai_chat.CombatTurn import COMBAT  # type: ignore[import-not-found]

    wanted = int(count if count is not None else COMBAT_START_LINES)
    by_id = {str(one.id): one for one in rows}
    chain: list[Any] = []
    at: Any = line
    while at is not None and len(chain) < wanted:
        if str(getattr(at, "channel", "ic") or "ic") in ("ic", "roll"):
            chain.append(at)
        parent = getattr(at, "parent_id", None)
        at = by_id.get(str(parent)) if parent else None
    told = [text for text in (shown_text(one).strip() for one in reversed(chain)) if text]
    if not told:
        return ""
    # The line asked about, marked as the latest, after the scene before it (the scenario suite, 2026-11-25: with six
    # unmarked lines, "attacks the white dragon wyrmling" was judged no fight against the calm lines before it).
    before = "\n".join(told[:-1])
    latest = f"{COMBAT['start_latest']}{told[-1]}"
    return f"{COMBAT['start_before']}{before}\n\n{latest}" if before else latest


def may_fight(people: Sequence[str], pcs: list[str], stances: Mapping[str, Mapping[str, Any]]) -> bool:
    """Whether a fight has a side against the party: someone on the scene (a wiki person or the VTT's alone) beyond
    the party whose stance is hostile, or not yet settled (the VTT's own rule then decides). Everyone else in it
    friendly or neutral is no fight."""
    party = set(pcs)
    for who in people:
        if who in party:
            continue
        stance = stances.get(who)
        if stance is None or str(stance.get("stance")) == "hostile":
            return True
    return False


class CombatTurnRequest(PlainModel):
    chat_id: str = Field(..., min_length=1)
    encounter_id: str = Field(..., min_length=1)
    person_id: str = Field(..., min_length=1)
    #: The person's own turn: their line, read for which of the VTT's options it describes (never one chosen
    #: for them). Without it, an AI-run combatant's turn.
    line_id: str | None = None


class CombatTurnRequestEnvelope(PlainModel):
    combat_turn: CombatTurnRequest


def attack_stakes(options: Mapping[str, Any], action_id: str, target_ids: Sequence[str]) -> dict[str, Any] | None:
    """The chosen attack's outcomes against its first target, as the VTT's combat_options states them before the roll
    (Zephyrex VTT 341bf55: actions[].outcomes[target_id], a save spell's from the target's side with save_dc set),
    with the action's name; None when it states none."""
    action = next((one for one in options.get("actions") or [] if str(one.get("id")) == action_id), None)
    outcomes = (action or {}).get("outcomes") or {}
    said = outcomes.get(target_ids[0]) if target_ids and isinstance(outcomes, Mapping) else None
    if not isinstance(said, Mapping) or not said.get("hit_at") or not said.get("on_hit"):
        return None
    return {"action": str((action or {}).get("name") or ""), **{key: said.get(key) for key in _STAKE_KEYS}}


_STAKE_KEYS = ("target_ac", "save_dc", "hit_at", "on_hit", "on_miss", "on_crit", "on_fumble")


class CombatTurn(PlainModel):
    acted: bool
    #: Why nothing was done: "not its turn", "no action", "holds", "no decision model", "the line describes no
    #: action" (the person's turn, which stays theirs), "no attack" (the person's line is a calm one: healing,
    #: talking, paying; the story tells it and the turn passes), "which target" (the line names its action but not
    #: whom, among ``choices``: the person is asked, and the turn stays theirs).
    reason: str = ""
    action_id: str | None = None
    #: The action's own name ("Magic Missile"), for the roll line to say (scen200, 2026-12-14: "Corin Ashvale casts at
    #: Brannoc Two-Fists: 9 damage" named no spell, and the story told a bolt of crimson flame).
    action_name: str | None = None
    #: The action's kind ("attack", "spell", "unarmed"): a grapple or shove is told as the target's save and what it
    #: did, never as a spell cast (Zephyrex VTT 43b6e05).
    action_kind: str | None = None
    target_ids: list[str] = Field(default_factory=list)
    #: With "which target": whom the line's action can be aimed at, by name, foes first.
    choices: list[str] = Field(default_factory=list)
    #: The VTT's result: hit, roll, damage, target_hp, target_defeated, steps…
    result: dict[str, Any] | None = None
    #: What the attack could bring, read from the VTT's options before it was taken (the operator, 2026-12-13: "I need
    #: to see the possible outcomes of every dice roll"): the action's name and, against its first target, the pack's
    #: target_ac, save_dc, hit_at, on_hit, on_miss, on_crit and on_fumble. None for an action the VTT states none for.
    stakes: dict[str, Any] | None = None
    #: With "out of reach": whom the line aims at and with what ("The Quay Watchman, with the Shortsword"). The turn
    #: stays theirs, for another action or a target in reach.
    detail: str | None = None


class CombatTurnEnvelope(PlainModel):
    combat_turn: CombatTurn


class CombatCheckRequest(PlainModel):
    chat_id: str = Field(..., min_length=1)
    leaf_id: str | None = None
    #: The line a telling follows (an AI turn's roll): whether the fight is over is read over every line after it up to
    #: the leaf, not the leaf alone (telling).
    since_id: str | None = None


class CombatCheckRequestEnvelope(PlainModel):
    combat_check: CombatCheckRequest


class CombatCheck(PlainModel):
    #: True when this call started the fight (false: one was already going, or none starts).
    started: bool
    encounter_id: str | None = None
    #: The VTT's order (round, whose turn, each combatant's initiative), when there's a fight.
    order: dict[str, Any] | None = None
    reason: str = ""


class CombatCheckEnvelope(PlainModel):
    combat_check: CombatCheck


def _is_pc(entity: Mapping[str, Any]) -> bool:
    """A player character: the wiki's PC tag (Party.py's rule), or a record whose kind says so."""
    from zephyrex.extensions.ai_chat.Party import PARTY  # type: ignore[import-not-found]

    return "pc" in (entity.get("kind"), entity.get("person_kind")) or PARTY["tag"] in (entity.get("tags") or [])


def left_the_fight(going: Mapping[str, Any], scene: Mapping[str, Any] | None) -> bool:
    """Whether the party's scene is no longer the fight's: both known and different."""
    fought_at = str(going.get("scene_id") or "")
    now = str((scene or {}).get("id") or "")
    return bool(fought_at and now and fought_at != now)


def fights_in(mode: str | None) -> bool:
    """Whether a campaign of this resolution mode runs fights in the VTT: rules as written (mechanical) and hybrid;
    narrative play, and a campaign with no mode, tells them in the story (the operator, 2026-12-02)."""
    return mode in ("mechanical", "hybrid")


def party_ids(
    found: Sequence[Mapping[str, Any]], seat: str | None, members: set[str], attacking: set[str]
) -> list[str]:
    """Who is the party in a fight: the seat, every PC, and a cast member whose own kind is unknown (an older record)
    unless the line brings them in to attack. A cast member whose kind says otherwise (npc, monster) is never party
    (build90's suite, The Crypt of the Pale Bishop: the ghoul was in the cast, so "charges the thing crouched among
    the bones" found no foe on the scene and no fight started)."""
    return [
        str(one["id"])
        for one in found
        if _is_pc(one)
        or str(one["id"]) == seat
        or (
            str(one["id"]) in members
            and str(one["id"]) not in attacking
            and not (one.get("person_kind") or one.get("kind") in ("npc", "monster"))
        )
    ]


async def _called(ability: Any, *args: Any, **kwargs: Any) -> Any:
    return await call_ability(ability, *args, **kwargs)


#: Each campaign's spells, read once a while (the VTT's spells_for_campaign is a query per call, and every line asks
#: whether a fight starts): (when read, the spells), by requester and campaign.
_SPELLS: dict[tuple[str, str], tuple[float, list[Any]]] = {}


def seen_as_in(said: str, people: Sequence[Mapping[str, Any]]) -> set[str]:
    """The people a line names by part of how the party sees them: "the half-orc" for "the half-orc dockhand" (run100's
    brakka, chat e203a515: "swings it at the half-orc" never named Brannoc Two-Fists, so no fight started). A "the"
    phrase of one or two words names someone when each of its words is in one of their aliases, and no one else on the
    scene fits it."""
    worded = [
        (str(one["id"]), [set(re.findall(r"[\w'-]+", str(alias).lower())) for alias in one.get("aliases") or []])
        for one in people
    ]
    found: set[str] = set()
    for match in re.finditer(r"\bthe\s+([\w'-]+)(?:\s+([\w'-]+))?", said, re.IGNORECASE):
        first, second = match.group(1).lower(), (match.group(2) or "").lower()
        for words in ({first}, {first, second} if second else None):
            if not words:
                continue
            fits = [who for who, aliases in worded if any(words <= alias for alias in aliases)]
            if len(fits) == 1:
                found.add(fits[0])
    return found


#: The people known to hold a sheet already (built here, or answered 422 by the VTT): never asked again.
_SHEETED: set[str] = set()


async def sheet_the_unsheeted(
    model_registry: Any, requester: str, found: Sequence[Mapping[str, Any]], party: Sequence[str]
) -> list[str]:
    """Each NPC or monster about to fight given a sheet from the VTT's compendium (rpg_builder's npc_sheet, its
    closest block by role and hint: never a model's numbers) when they have none. The VTT reads hit points only
    from a sheet, so an unsheeted combatant fought at hp None and could never be downed (run100's pell, chat
    8a8a8ef6: the cellar raid's one foe, Delia Marsh, and the fight never ended). The ids given one now."""
    from zephyrex.extensions.ai_chat.WikiReads import npc_sheet  # type: ignore[import-not-found]

    built: list[str] = []
    for one in found:
        who = str(one.get("id") or "")
        kind = one.get("person_kind") or one.get("kind")
        if not who or who in party or who in _SHEETED or kind not in ("npc", "monster"):
            continue
        role = str(one.get("unnamed_as") or one.get("summary") or one.get("name") or "")
        hint = str(one.get("summary") or one.get("entry") or "")[:400]
        try:
            made = await npc_sheet(model_registry, requester, who, role, hint)
        except HTTPException:
            # 422: a sheet already, or a pack with no NPC blocks (dh2); 404 to anyone but the campaign's GM.
            made = None
        _SHEETED.add(who)
        if made:
            built.append(who)
    return built


SPELLS_KEEP_SECONDS = 600.0


async def _campaign_spells(ability: Any, requester: str, campaign: str) -> list[Any]:
    """The campaign system's spells, from a recent read or the VTT; none when it refuses (no cast is spelled out then,
    and the fight is still judged)."""
    now = time.monotonic()
    kept = _SPELLS.get((requester, campaign))
    if kept is not None and now - kept[0] < SPELLS_KEEP_SECONDS:
        return kept[1]
    try:
        answer = await _called(ability, requester, campaign)
    except HTTPException:
        return []
    spells = list(answer.get("spells") or []) if isinstance(answer, dict) else []
    _SPELLS[(requester, campaign)] = (now, spells)
    return spells


class CombatCheckManager(AbstractBLLManager[Any], RouterMixin):
    """Custom routes only: whether the story has started a fight, and the VTT's encounter opened for it."""

    prefix: ClassVar[str | None] = "/v1/ai_chat/combat_check"
    tags: ClassVar[list[str] | None] = ["AI Chat"]
    auth_type: ClassVar[AuthType] = AuthType.JWT
    routes_to_register: ClassVar[list[RouteType] | None] = []

    @custom_route(
        method="POST",
        path="",
        input_model=CombatCheckRequestEnvelope,
        output_model=CombatCheckEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="Whether the story's latest line starts a fight; if so the VTT's encounter, initiative rolled",
    )
    async def combat_check_route(self, body: CombatCheckRequestEnvelope) -> CombatCheckEnvelope:
        """Live run 4 (Zephyrex RPG, 2026-11-23): "Roll initiative!" opened no encounter, so no AI combatant
        ever got a turn. The decision model says whether the latest line starts a fight; the VTT opens it
        with everyone on the scene, rolls initiative under its pack and starts round 1."""
        from zephyrex.extensions.AbstractExtensionProvider import loaded_ability
        from zephyrex.extensions.ai_campaign.BLL_AI_Campaign import (  # type: ignore[import-not-found]
            CampaignFrameManager,
            frame_for,
        )
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import (
            AIChatManager,
            ChatManager,
            ChatMessageManager,
            certain,
            shown_text,
            wiki_campaign_for,
        )
        from zephyrex.extensions.ai_chat.BLL_AI_Session import play_context  # type: ignore[import-not-found]
        from zephyrex.extensions.ai_chat.CombatTurn import (
            COMBAT,
            answered_stances,
            assailed,
            assaults,
            combat_stances,
        )
        from zephyrex.extensions.ai_chat.MapStep import _named  # type: ignore[import-not-found]
        from zephyrex.extensions.ai_chat.NpcAuthor import attackers  # type: ignore[import-not-found]
        from zephyrex.extensions.ai_chat.WikiReads import (
            scene_now,
            scene_people,
            world_entities_by_id,
        )

        asked = body.combat_check
        requester = str(self.requester.id)
        chat = ChatManager(requester_id=requester, model_registry=self.model_registry).get(id=asked.chat_id)
        wiki = wiki_campaign_for(
            CampaignFrameManager(requester_id=requester, model_registry=self.model_registry), chat.campaign_id
        )
        current = loaded_ability(self.model_registry, "rpg_combat", "current_encounter")
        start = loaded_ability(self.model_registry, "rpg_combat", "start_encounter")
        roll = loaded_ability(self.model_registry, "rpg_combat", "roll_initiative")
        begin = loaded_ability(self.model_registry, "rpg_combat", "start_combat")
        if not wiki or None in (current, start, roll, begin):
            return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="no combat here"))
        # Combat only where the rules decide (the operator, 2026-12-02: "Combat should only be an option in RAW mode,
        # not narrative mode"): rules as written and hybrid play fight; narrative play (the default, a campaign with
        # no mode chosen) tells its fights in the story.
        frames = CampaignFrameManager(requester_id=requester, model_registry=self.model_registry)
        frame = await asyncio.to_thread(frame_for, frames, chat.campaign_id)
        if not fights_in(getattr(frame, "resolution_mode", None)):
            # A fight still open from before (a campaign played by the rules until now, or one left by a failure) is
            # ended, so no line waits on its turns (the operator's dev campaign, 2026-12-02: every line held at Brakka's
            # turn of a fight nothing would play).
            ending = loaded_ability(self.model_registry, "rpg_combat", "end_encounter")
            going = await _called(current, requester, wiki)
            if ending is not None and isinstance(going, dict) and going.get("id") and going.get("status") != "ended":
                try:
                    await _called(ending, requester, str(going["id"]))
                except HTTPException:
                    pass
            return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="narrative play"))
        going = await _called(current, requester, wiki)
        # Only a running fight is one already going: an encounter still in setup (a start that failed, or one
        # the GM is preparing) is started, never a reason to stop (Zephyrex RPG's live run, chat 54763f15:
        # one stuck in setup at round 0).
        if isinstance(going, dict) and going.get("id") and going.get("status") == "running":
            # A fight the party has walked away from is over for the story (scen202: the tavern brawl ran on, Brannoc
            # striking Corin in the Lantern, while the seat stood at the Customs House three streets off): the VTT ends
            # it when the party's scene is no longer the fight's.
            if left_the_fight(going, await scene_now(self.model_registry, requester, wiki)):
                ending = loaded_ability(self.model_registry, "rpg_combat", "end_encounter")
                if ending is not None:
                    try:
                        await _called(ending, requester, str(going["id"]))
                    except HTTPException:
                        pass
                    else:
                        return CombatCheckEnvelope(
                            combat_check=CombatCheck(started=False, encounter_id=str(going["id"]), reason="left")
                        )
            # A fight ends when the story ends it (the scenario suite, 2026-11-25, The Split Antler: the fight at the
            # troll den was still running at the town gate the next morning, so no roll was asked again). Asked of the
            # decision model each round; ended by the VTT only on a confident answer (contract decide_certainty).
            over = await self._over(asked, chat, requester, str(going["id"]), going)
            if over:
                return CombatCheckEnvelope(
                    combat_check=CombatCheck(started=False, encounter_id=str(going["id"]), reason="over")
                )
            # A line that names a combatant may turn them ("the guard surrenders", "she turns on them"): asked
            # again, and the VTT's set_disposition moves them (the operator, 2026-11-24).
            turned = await self._turned(asked, chat, wiki, going, requester)
            return CombatCheckEnvelope(
                combat_check=CombatCheck(started=False, encounter_id=str(going["id"]), order=turned, reason="already")
            )
        waiting = str(going["id"]) if isinstance(going, dict) and going.get("id") else None
        rows = ChatMessageManager(requester_id=requester, model_registry=self.model_registry).list(chat_id=chat.id)
        line = next((one for one in rows if asked.leaf_id and str(one.id) == asked.leaf_id), None) or (
            max(rows, key=lambda one: (str(one.created_at), str(one.id))) if rows else None
        )
        if line is None:
            return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="no line"))
        if getattr(line, "channel", None) == "roll":
            # The VTT's own line (a hold, a blow, a check) tells what the rules already resolved; it never starts a
            # fight (run105e, 2026-12-08: "Orla Fenn holds." and "Tobin Reddle holds.", left at a fight's end, were read
            # as a new fight at 0.62 and 0.75 on lines that read a letter aloud and went down a stair).
            return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="a roll line"))
        if str(getattr(line, "channel", None) or "ic") != "ic":
            # Out of character never enters the story, so it never starts a fight; asked about, the story line before
            # it was read as the latest (scen198's ooc-dawn: the GM's answer about the dawn bell was judged on Mags's
            # "You're barred" two lines up, a fight at 0.53).
            return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="out of character"))
        from zephyrex.extensions.ai_chat.PlayerLines import without_banners  # type: ignore[import-not-found]

        if not without_banners(str(shown_text(line))).strip():
            # The scene banner the round saved is the app's mark, not a story line: the line it follows is the one
            # asked about (ChatView asks with the banner's id after a scene change).
            parent = getattr(line, "parent_id", None)
            line = next((one for one in rows if parent and str(one.id) == str(parent)), None)
            if line is None:
                return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="no line"))
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import shown_text as _shown

        parent_line = next((one for one in rows if line.parent_id and str(one.id) == str(line.parent_id)), None)
        if parent_line is not None and getattr(parent_line, "channel", None) == "roll":
            from zephyrex.extensions.ai_chat.RollOutcome import a_blow_told  # type: ignore[import-not-found]

            if a_blow_told(str(_shown(parent_line))):
                # The narration that answers the VTT's blow tells that blow, never a new fight (scen200's Tavern Start,
                # 2026-12-14: Brakka's warhammer "crushing the half-orc dockhand's skull", told under "hit, 7 damage;
                # 0 HP left; down.", was a new fight at 0.90, and the bystanders held a round for nothing).
                return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="tells the blow"))
        if only_holds(str(_shown(line))):
            # A line that only says who holds tells no one doing anything, whoever saved it (scen106's seat-switch,
            # 2026-12-09: Ysolde's and Delia's own replies were the VTT's "Ysolde Varrin holds.", saved in character,
            # and read as a new fight).
            return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="only a hold"))
        # A spell the line casts, spelled out before the question (SpellCast.py; the operator, 2026-11-26: "x casts y
        # (spell effects) on z"): the campaign system's spells through the VTT's spells_for_campaign, when it has it.
        cast: str | None = None
        spells_for = loaded_ability(self.model_registry, "rpg_traits", "spells_for_campaign")
        if spells_for is not None:
            from zephyrex.extensions.ai_chat.BLL_AI_Chat import shown_text
            from zephyrex.extensions.ai_chat.SpellCast import spell_line  # type: ignore[import-not-found]

            listed = await _campaign_spells(spells_for, requester, wiki)
            cast = spell_line(shown_text(line), listed or [])
        question = {
            "type": "choice",
            "instructions": f"{cast} {COMBAT['start_question']}" if cast else str(COMBAT["start_question"]),
            "criteria": [str(COMBAT["start_yes"]), str(COMBAT["start_no"])],
        }
        chats = AIChatManager(requester_id=requester, model_registry=self.model_registry)
        answers = await chats._decide("Combat: start", asked, start_state(rows, line), {"fight": question})
        if not (answers or {}).get("fight"):
            # Not "no": the decision model gave nothing (its DecisionCall says why), so the caller may ask again.
            return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="no decision"))
        if ((answers or {}).get("fight") or {}).get("choice") != COMBAT["start_yes"]:
            return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="no fight"))
        # Starting a fight is a large action: only on a confident answer (contract decide_certainty).
        if not certain((answers or {}).get("fight"), "Combat: start"):
            return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="not sure enough of a fight"))
        if waiting is not None:
            encounter_id = waiting
        else:
            scene = await scene_now(self.model_registry, requester, wiki)
            people = await scene_people(self.model_registry, requester, wiki)
            if not people:
                return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="no one on the scene"))
            # Who is on which side: the party friendly, each other person on the scene put to the decision model,
            # asked only once a fight starts (Zephyrex RPG's r47, chat 20845cf2: the foe came out neutral, so no
            # one could aim at it). Unanswered, the VTT's own rule stands for them.
            seat, _marks = await asyncio.to_thread(play_context, requester, self.model_registry, chat.id)
            # The seat is always in its own fight (build91's suite, The Missing Merchant: Inspector Mira Kettle's
            # place had fallen behind the story, so the fight she drew her rapier in opened without her).
            if seat and str(seat) not in {str(one) for one in people}:
                people = [*people, str(seat)]
            found = await asyncio.to_thread(world_entities_by_id, self.model_registry, requester, list(people))
            # With their kind, so a group is named by its head noun ("the rivermen": MapStep.group_heads), and their
            # aliases and how the party sees them (run100's brakka, chat e203a515: "swings it at the half-orc" never
            # named Brannoc Two-Fists, so no foe stood on the scene and no fight started).
            named = [
                {
                    "id": str(one["id"]),
                    "name": str(one.get("name") or ""),
                    "kind": one.get("kind"),
                    "person_kind": one.get("person_kind"),
                    "aliases": [*(one.get("aliases") or []), *([one["unnamed_as"]] if one.get("unnamed_as") else [])],
                }
                for one in found
                if one.get("name")
            ]
            # The party: the seat, every PC (the wiki's PC tag, or a person_kind of "pc": a world entity's kind is
            # "person", so kind "pc" never matched, and Tam was asked about and turned on the seat), and, until the
            # wiki's world entity carries the person's own kind (asked of Zephyrex RPG Wiki), the chat's cast less
            # whoever the line brings in to attack (an authored creature joins the cast: on build56 the drowned
            # thing came out friendly).
            said = shown_text(line)
            members = {str(one) for one in getattr(chat, "character_ids", None) or []}
            attacking_ids = set(attackers(said, named))
            pcs = party_ids(found, seat, members, attacking_ids)
            # Each one's own disposition toward the others (the operator, 2026-11-24: "Combat sides should be
            # based on character disposition not blanket red team and blue team"): the chat's, then the
            # wiki's current attitude; the decision model only where there's none or the line names them.
            reading = loaded_ability(self.model_registry, "rpg_core", "current_attitudes")
            attitudes: Any = {}
            if reading is not None:
                try:
                    attitudes = await _called(reading, self.model_registry, requester, wiki, list(people)) or {}
                except HTTPException:
                    attitudes = {}
            # Whoever the line brings in to attack is hostile to the party, unasked (build56: the drowned thing,
            # asked, could come out neutral or friendly, and the seat had no one to strike).
            dispositions = dict(getattr(chat, "dispositions", None) or {})
            seen = seen_as_in(said, named)
            # And whoever the line has strike one of the party, or be struck by one (run100's brakka: Brannoc, swung at
            # as "the half-orc" and swinging at "your head", came out friendly and no fight started).
            struck = assailed(assaults(said, named, sorted(pcs), seen_as_in), sorted(pcs))
            attacking = [
                one
                for one in dict.fromkeys([*attackers(said, named), *struck])
                if one not in pcs and not dispositions.get(one)
            ]
            for one in attacking:
                dispositions[one] = {"party": "hostile"}
            stances, stance_asked = combat_stances(
                named,
                pcs,
                dispositions,
                attitudes if isinstance(attitudes, dict) else {},
                [one["id"] for one in named if (_named(said, one) or one["id"] in seen) and one["id"] not in attacking],
            )
            stood = await chats._decide("Combat: disposition", asked, said, stance_asked) if stance_asked else None
            fighting = answered_stances(stances, stood, stance_asked, pcs)
            # No foe, no fight (the operator, 2026-11-25, "Wtf was that roll holds line about?"): a brawl among people
            # not on the scene opened an encounter of the party and a neutral constable, and each AI turn had no one
            # to strike. Started only when someone on the scene is, or may yet be (the VTT settles them), against the
            # party.
            if not may_fight([str(one) for one in people], pcs, fighting):
                return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="no foe on the scene"))
            # Everyone who can fight has hit points before the encounter reads them.
            await sheet_the_unsheeted(self.model_registry, requester, found, pcs)
            opening: dict[str, Any] = {"scene_id": str(scene["id"]) if scene else None, "person_ids": people}
            takes = inspect.signature(start).parameters if start is not None else {}
            if fighting and "dispositions" in takes:
                # Only what the VTT can't read itself: the story's stances and the wiki's current attitude (it
                # reads the wiki's default rows on its own).
                opening["dispositions"] = {
                    who: {"disposition": str(stance["stance"]), "hostile_to": list(stance["hostile_to"])}
                    for who, stance in fighting.items()
                }
            elif fighting and "sides" in takes:
                opening["sides"] = {who: str(stance["stance"]) for who, stance in fighting.items()}
            made = await _called(start, requester, wiki, **opening)
            encounter_id = str(made.get("id") or made.get("encounter_id") or "") if isinstance(made, dict) else ""
            if not encounter_id:
                return CombatCheckEnvelope(combat_check=CombatCheck(started=False, reason="the VTT opened no fight"))
            if isinstance(made, dict) and made.get("status") == "running":
                # The VTT starts a fight at once (initiative rolled, round 1 begun): what's left are the stances it
                # couldn't settle, put to the decision model among its own options.
                in_line = [one["id"] for one in named if _named(said, one) or one["id"] in seen]
                settled_order = await self._open_choices(asked, said, encounter_id, made, requester, pcs, in_line)
                return CombatCheckEnvelope(
                    combat_check=CombatCheck(started=True, encounter_id=encounter_id, order=settled_order)
                )
        # Each step's answer is read: a fight the VTT couldn't start is said, never reported as started (Zephyrex
        # RPG's live run, chat 54763f15: pregens without sheets rolled no initiative, and the fight sat in setup).
        rolled: Any = None
        order: Any = None
        refused = ""
        try:
            rolled = await _called(roll, requester, encounter_id)
            order = await _called(begin, requester, encounter_id)
        except HTTPException as failed:
            detail = failed.detail
            refused = str(detail.get("message") if isinstance(detail, dict) else detail)
        if isinstance(order, dict) and order.get("status") == "running":
            if order.get("open_choices") and waiting is None:
                in_line = [one["id"] for one in named if _named(said, one) or one["id"] in seen]
                order = await self._open_choices(asked, said, encounter_id, order, requester, pcs, in_line)
            return CombatCheckEnvelope(combat_check=CombatCheck(started=True, encounter_id=encounter_id, order=order))
        unrolled = [
            f"{one.get('name')}: {one.get('reason')}"
            for one in (rolled.get("unrolled") if isinstance(rolled, dict) else None) or []
            if isinstance(one, dict)
        ]
        reason = "; ".join([one for one in [refused or "the VTT didn't start it", *unrolled] if one])
        if waiting is None:
            # The encounter made just now isn't left half made, so the next fight can start.
            ending = loaded_ability(self.model_registry, "rpg_combat", "end_encounter")
            if ending is not None:
                try:
                    await _called(ending, requester, encounter_id)
                except HTTPException:
                    pass  # it couldn't be ended: it stays in setup, and the next check starts it
        return CombatCheckEnvelope(
            combat_check=CombatCheck(
                started=False,
                encounter_id=None if waiting is None else encounter_id,
                reason=f"the VTT couldn't start the fight: {reason}",
            )
        )

    async def _over(
        self, asked: Any, chat: Any, requester: str, encounter_id: str, going: Mapping[str, Any] | None = None
    ) -> bool:
        """Whether the latest line ends the running fight; if so (confidently), the VTT ends the encounter."""
        from zephyrex.extensions.AbstractExtensionProvider import loaded_ability

        # A fight over by its sides is over, whatever is told: the VTT says so (Zephyrex VTT 5c2e124, over_by_sides;
        # run105e, 2026-12-08: pell's rivermen down in round 1 and nine more rounds, chaos's seven rounds with no one
        # hostile). Mechanics, never a read, and never rpg-ai's own rule: the VTT ends a fight whose foes are down
        # itself, and reports one with no hostiles for its host to end. A non-GM gets false.
        if (going or {}).get("over_by_sides") is True:
            ending = loaded_ability(self.model_registry, "rpg_combat", "end_encounter")
            if ending is None:
                return False
            try:
                await _called(ending, requester, encounter_id)
            except HTTPException:
                return False
            return True
        # Mechanics first (Zephyrex VTT 100baaf, 2026-12-07): a fight where a blow was struck this round or the last
        # (quiet_rounds 0) is never over, however calm a line reads; Self Hosted AI's bench of run105b showed most lines
        # of a running fight read as talk. A VTT that doesn't report quiet_rounds leaves it to the read alone.
        quiet = (going or {}).get("quiet_rounds")
        if isinstance(quiet, int) and quiet < 1:
            return False
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import AIChatManager, ChatMessageManager, certain
        from zephyrex.extensions.ai_chat.CombatTurn import COMBAT

        ending = loaded_ability(self.model_registry, "rpg_combat", "end_encounter")
        if ending is None:
            return False
        rows = ChatMessageManager(requester_id=requester, model_registry=self.model_registry).list(chat_id=chat.id)
        line = next((one for one in rows if asked.leaf_id and str(one.id) == asked.leaf_id), None) or (
            max(rows, key=lambda one: (str(one.created_at), str(one.id))) if rows else None
        )
        if line is None:
            return False
        # Which kind of line the latest is, over that line alone; over when it is a calm kind (contract
        # combat_turn.$over_kinds; the d1lab, 2026-11-26: "does this line end the fight?" was never yes once the fight
        # had ended, so the tavern brawl ran on through the Customs House). Read over the whole telling (telling).
        question = {
            "type": "choice",
            "instructions": str(COMBAT["over_kinds_question"]),
            "criteria": {**dict(COMBAT["over_fighting"]), **dict(COMBAT["over_calm"])},
        }
        chats = AIChatManager(requester_id=requester, model_registry=self.model_registry)
        told = telling(line, rows, asked.since_id)
        if not told or only_holds(told):
            return False  # no read of the fight's end: the streak stands (combat_turn.$hold_told)
        # A line read once is no new evidence: the streak counts lines, not checks (run105b, chat 5c70f69b: Ysolde's
        # one line read calm at 05:18:25 and again at 05:19:47 ended the betrayal fight with no one down).
        read_key = f"{encounter_id}:line"
        if CALM_READS.get(read_key) == str(line.id):
            return False
        CALM_READS.set(read_key, str(line.id))
        answers = await chats._decide("Combat: over", asked, told, {"over": question})
        answer = (answers or {}).get("over") or {}
        calm = answer.get("choice") in COMBAT["over_calm"] and certain(answer, "Combat: over")
        # Ended only on calm checks in a row (Self Hosted AI's calibration of run98's 99 calls, 2026-12-04: the cut
        # stays, and most wrong ends were one bystander's calm line mid-brawl, Ysolde sipping wine as the stools flew):
        # a fight read calm once waits one more check; a fighting read starts the count again (combat_turn.over_streak).
        streak = (int(CALM_READS.get(encounter_id) or 0) + 1) if calm else 0
        CALM_READS.set(encounter_id, streak)
        if streak < int(COMBAT.get("over_streak", 2)):
            return False
        CALM_READS.set(encounter_id, 0)
        try:
            await _called(ending, requester, encounter_id)
        except HTTPException:
            return False
        return True

    async def _open_choices(
        self,
        asked: Any,
        said: str,
        encounter_id: str,
        order: dict[str, Any],
        requester: str,
        party: Sequence[str] = (),
        in_line: Sequence[str] = (),
    ) -> dict[str, Any]:
        """The VTT's open_choices settled by the decision model among its options, each through set_disposition;
        the order as it stands after."""
        from zephyrex.extensions.AbstractExtensionProvider import loaded_ability
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import AIChatManager
        from zephyrex.extensions.ai_chat.CombatTurn import defaulted_choices, open_questions, settled

        choices = [one for one in order.get("open_choices") or [] if isinstance(one, dict)]
        setting = loaded_ability(self.model_registry, "rpg_combat", "set_disposition")
        questions = open_questions(choices)
        if not questions or setting is None:
            return order
        # The party never turns on itself and a bystander stays out, without a model call; only the people the
        # line names are asked.
        preset = defaulted_choices(choices, party, in_line)
        asking = {key: question for key, question in questions.items() if key not in preset}
        chats = AIChatManager(requester_id=requester, model_registry=self.model_registry)
        decided = await chats._decide("Combat: disposition", asked, said, asking) if asking else {}
        answers = {**preset, **(decided or {})}
        hostile_now = {
            str(one.get("person_id")): [str(other) for other in one.get("hostile_to") or []]
            for one in order.get("combatants") or []
            if isinstance(one, dict) and one.get("person_id")
        }
        for call in settled(choices, answers, hostile_now):
            try:
                answered = await _called(
                    setting,
                    requester,
                    encounter_id,
                    call["person_id"],
                    disposition=call["disposition"],
                    hostile_to=call["hostile_to"],
                )
            except HTTPException:
                continue
            if isinstance(answered, dict):
                order = answered
                hostile_now[call["person_id"]] = list(call["hostile_to"])
        return order

    async def _turned(self, asked: Any, chat: Any, wiki: str, order: dict[str, Any], requester: str) -> dict[str, Any]:
        """Mid-fight, each combatant the latest line names asked how they stand now; one the answer turns is
        moved by the VTT's set_disposition (hostile: against the party; otherwise toward no one)."""
        from zephyrex.extensions.AbstractExtensionProvider import loaded_ability
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import CONTRACT, AIChatManager, ChatMessageManager, shown_text
        from zephyrex.extensions.ai_chat.CombatTurn import COMBAT, turns_taken
        from zephyrex.extensions.ai_chat.MapStep import _named

        setting = loaded_ability(self.model_registry, "rpg_combat", "set_disposition")
        if setting is None or not getattr(asked, "leaf_id", None):
            return order
        try:
            line = ChatMessageManager(requester_id=requester, model_registry=self.model_registry).get(id=asked.leaf_id)
        except HTTPException:
            return order
        # The whole telling the check follows, as the fight's end reads it: after an AI turn the leaf is its calm last
        # line (scen106's brakka: "The watchman's blade now points directly at Brakka" sat mid-telling, never asked).
        since = getattr(asked, "since_id", None)
        rows = (
            ChatMessageManager(requester_id=requester, model_registry=self.model_registry).list(chat_id=chat.id)
            if since
            else []
        )
        said = telling(line, rows, since) if since else shown_text(line)
        combatants = [one for one in order.get("combatants") or [] if isinstance(one, dict) and one.get("person_id")]
        from zephyrex.extensions.ai_chat.WikiReads import world_entities_by_id

        ids = [str(one["person_id"]) for one in combatants]
        entities = {
            str(row["id"]): row
            for row in await asyncio.to_thread(world_entities_by_id, self.model_registry, requester, ids)
        }
        # The party as at the start: PCs, and (until the wiki carries a person's kind) the chat's cast not now hostile.
        members = {str(one) for one in getattr(chat, "character_ids", None) or []}
        party = [
            str(one["person_id"])
            for one in combatants
            if _is_pc(entities.get(str(one["person_id"])) or {})
            or (str(one["person_id"]) in members and one.get("disposition") != "hostile")
        ]
        named = [
            one
            for one in combatants
            if _named(
                said, {"name": one.get("name") or "", "kind": one.get("kind"), "person_kind": one.get("person_kind")}
            )
        ]
        named = [one for one in named if str(one["person_id"]) not in party]
        if not named:
            return order
        questions = {
            f"disposition_{one['person_id']}": {
                "type": "choice",
                "instructions": str(COMBAT["disposition_question"])
                .replace("{{name}}", str(one.get("name") or ""))
                .replace(
                    "{{known}}",
                    str(COMBAT["disposition_known"]).replace("{{stances}}", str(one.get("disposition") or "neutral")),
                ),
                "criteria": dict(COMBAT["stances"]),
            }
            for one in named
        }
        chats = AIChatManager(requester_id=requester, model_registry=self.model_registry)
        answers = await chats._decide("Combat: disposition", asked, said, questions)
        level = float(CONTRACT["decide_certainty"]["Combat: turn sides"])
        for person_id, picked in turns_taken(named, answers, list(COMBAT["stances"]), level, party):
            try:
                answered = await _called(
                    setting,
                    requester,
                    str(order["id"]),
                    person_id,
                    disposition=picked,
                    hostile_to=party if picked == "hostile" else [],
                )
            except HTTPException:
                continue
            if isinstance(answered, dict):
                order = answered
        return order


class CombatTurnManager(AbstractBLLManager[Any], RouterMixin):
    """Custom routes only (an action manager)."""

    prefix: ClassVar[str | None] = "/v1/ai_chat/combat_turn"
    tags: ClassVar[list[str] | None] = ["AI Chat"]
    auth_type: ClassVar[AuthType] = AuthType.JWT
    routes_to_register: ClassVar[list[RouteType] | None] = []

    @custom_route(
        method="POST",
        path="",
        input_model=CombatTurnRequestEnvelope,
        output_model=CombatTurnEnvelope,
        authentication_type="jwt",
        expose_in=(ExposeIn.REST,),
        openapi_tags=("AI Chat",),
        summary="An AI-run combatant's turn: the VTT's options to the decision models, the picks resolved by the VTT",
    )
    async def combat_turn_route(self, body: CombatTurnRequestEnvelope) -> CombatTurnEnvelope:
        from zephyrex.extensions.AbstractExtensionProvider import loaded_ability
        from zephyrex.extensions.ai_chat.BLL_AI_Chat import AIChatManager, ChatManager
        from zephyrex.extensions.ai_chat.CombatTurn import (
            COMBAT,
            aim_choices,
            combat_pick,
            combat_questions,
            side_toward,
            target_side,
        )
        from zephyrex.extensions.ai_chat.WikiReads import world_entities_by_id

        asked = body.combat_turn
        requester = str(self.requester.id)
        chat = ChatManager(requester_id=requester, model_registry=self.model_registry).get(id=asked.chat_id)
        read = loaded_ability(self.model_registry, "rpg_combat", "combat_options")
        act = loaded_ability(self.model_registry, "rpg_combat", "take_combat_action")
        if read is None or act is None:
            raise HTTPException(status_code=409, detail={"message": "The VTT has no combat here", "code": "no_combat"})

        called = _called
        advance = loaded_ability(self.model_registry, "rpg_combat", "next_turn")

        async def passed() -> None:
            # The turn passes on once this combatant has acted or held (the VTT's next_turn).
            if advance is not None:
                await called(advance, requester, asked.encounter_id)

        options = await called(read, requester, asked.encounter_id, asked.person_id)
        if not isinstance(options, dict):
            raise HTTPException(status_code=422, detail={"message": "No combat options", "code": "no_options"})
        if not options.get("turn"):
            return CombatTurnEnvelope(combat_turn=CombatTurn(acted=False, reason="not its turn"))
        # The person and everyone they might aim at, in one read: a target is said with how the party sees them
        # (contract combat_turn.$target_seen_as).
        aimed = [str(one.get("person_id")) for one in options.get("targets") or [] if one.get("person_id")]
        rows = await asyncio.to_thread(world_entities_by_id, self.model_registry, requester, [asked.person_id, *aimed])
        by_id = {str(row.get("id")): row for row in rows if isinstance(row, Mapping)}
        person: dict[str, Any] = dict(by_id.get(str(asked.person_id)) or {})
        seen_as = {
            target: [str(row.get("unnamed_as") or ""), *(str(alias) for alias in row.get("aliases") or [])]
            for target, row in by_id.items()
            if target != str(asked.person_id)
        }
        # Each target's side toward this combatant: against, with, or apart (CombatTurn.side_toward), from every
        # combatant's disposition toward the party in the running fight.
        current = loaded_ability(self.model_registry, "rpg_combat", "current_encounter")
        order = await called(current, requester, str(chat.campaign_id)) if current is not None else None
        if isinstance(order, dict) and isinstance(order.get("encounter"), dict):
            order = order["encounter"]
        stood = {
            str(one.get("person_id")): str(one.get("disposition") or "neutral")
            for one in (order.get("combatants") if isinstance(order, dict) else None) or []
            if isinstance(one, dict) and one.get("person_id")
        }
        sides = (
            {
                str(one.get("person_id")): side_toward(
                    stood.get(str(asked.person_id)), stood.get(str(one.get("person_id"))), bool(one.get("hostile"))
                )
                for one in options.get("targets") or []
            }
            if stood
            else None
        )
        name = str(person.get("name") or "They")
        line_text = ""
        if asked.line_id:
            from zephyrex.extensions.ai_chat.BLL_AI_Chat import ChatMessageManager, shown_text

            said = ChatMessageManager(requester_id=requester, model_registry=self.model_registry).get(id=asked.line_id)
            if str(said.chat_id) != asked.chat_id:
                raise HTTPException(
                    status_code=422, detail={"message": "The line must be in the chat", "code": "validation_error"}
                )
            line_text = shown_text(said)
        by_line = bool(asked.line_id)
        questions, by_action, by_target = combat_questions(
            options, name, str(person.get("summary") or ""), by_line, seen_as, sides
        )
        if not questions:
            await passed()
            return CombatTurnEnvelope(combat_turn=CombatTurn(acted=False, reason="no action"))
        if not by_line and not any(one.get("hostile") for one in options.get("targets") or []):
            # No foe on their side of it: an AI-run combatant holds, with no call (Self Hosted AI's score of scen106,
            # 2026-12-09: 1,143 of 1,843 AI turns listed no one hostile, where any action would strike a friend).
            await passed()
            return CombatTurnEnvelope(combat_turn=CombatTurn(acted=False, reason="holds"))
        chats = AIChatManager(requester_id=requester, model_registry=self.model_registry)

        # Each named with how the party sees them too, as the target question says them (decide198b, 2026-12-13: with
        # the descriptions here and in the criteria, Garrow's shove at "the landlady" chose Mags at 0.95, 5 of 5,
        # against 0.36 with the criteria alone and Brakka at 0.27 with neither).
        def fighter(one: Mapping[str, Any]) -> str:
            shown = [
                text
                for text in dict.fromkeys(
                    str(said or "").strip() for said in seen_as.get(str(one.get("person_id")), [])
                )
                if text and text.casefold() != str(one.get("name") or "").casefold()
            ]
            return f"{one.get('name')}{''.join(f', {text}' for text in shown)}"

        state = f"{name}, {options.get('hp')}/{options.get('hp_max')} hit points, in a fight against: " + ", ".join(
            f"{fighter(one)} ({COMBAT['side_word'][target_side(one, sides)]}, {one.get('hp')} hit points)"
            for one in options.get("targets") or []
        )
        if by_line:
            state = f"{state}\n\n{name}'s player: {line_text}"
            # What kind of line it is, asked with the rest (the d1lab's over_kinds, AUC 1.00): a calm line is no
            # attack, whatever option it might be bent into (build96's Tavern Start: "casts Cure Wounds on the
            # half-orc's broken knuckles" was taken as "attacks Brannoc, 7 damage").
            questions = {
                **questions,
                "kind": {
                    "type": "choice",
                    "instructions": str(COMBAT["over_kinds_question"]),
                    "criteria": {**dict(COMBAT["over_fighting"]), **dict(COMBAT["over_calm"])},
                },
            }
        answers = await chats._decide("Combat: person's turn" if by_line else "Combat: turn", asked, state, questions)
        if answers is None:
            return CombatTurnEnvelope(combat_turn=CombatTurn(acted=False, reason="no decision model"))
        kind = (answers.get("kind") or {}).get("choice") if by_line else None
        if kind in COMBAT["over_calm"] or kind in COMBAT["turn_without_blow"]:
            # Their turn is what the story tells of that line; the order moves on. A dodge or an order called mid-fight
            # is a turn taken with no blow (contract combat_turn.$turn_without_blow).
            await passed()
            return CombatTurnEnvelope(combat_turn=CombatTurn(acted=False, reason="no attack"))
        about: dict[str, str] = {}
        called_as: dict[str, str] = {}
        if by_line:
            # What the world says of each target, for the line's words to find the one it names.
            ids = [str(one.get("person_id")) for one in options.get("targets") or [] if one.get("person_id")]
            found = await asyncio.to_thread(world_entities_by_id, self.model_registry, requester, ids)
            about = {
                str(one.get("id")): " ".join(
                    str(part)
                    for part in (
                        one.get("name"),
                        " ".join(one.get("aliases") or []),
                        " ".join(one.get("keywords") or []),
                        one.get("unnamed_as"),
                        one.get("summary"),
                        " ".join(one.get("tags") or []),
                    )
                    if part
                )
                for one in found
            }
            # What each is called, read first (CombatTurn.line_target, scen200's Tavern Start, 2026-12-14).
            called_as = {
                str(one.get("id")): " ".join(
                    str(part)
                    for part in (one.get("name"), " ".join(one.get("aliases") or []), one.get("unnamed_as"))
                    if part
                )
                for one in found
            }
        pick = combat_pick(
            answers,
            options,
            by_action,
            by_target,
            line_text if by_line else None,
            about,
            name if by_line else "",
            called_as if by_line else None,
        )
        if pick is None and by_line:
            # Whom the line surely names is settled before anyone is asked whom (scen199's jump-the-watchman,
            # 2026-12-14: "attacks the watchman with his shortsword", the watchman sure at 0.97 but out of the
            # shortsword's reach, was asked as "Whom does Fennick Quill strike?" among those in reach only, and the blow
            # landed on Corin Ashvale, his own party). In order: a line at someone already down holds; a sure target out
            # of reach is said so; only a line that names no one surely is asked whom (unpicked_turn).
            whom = aim_choices(answers, options, by_action)
            far = out_of_reach(answers, options, by_action, by_target)
            fallen = far is None and await self._at_the_fallen(requester, asked.encounter_id, line_text, options)
            reason, detail = unpicked_turn(whom, fallen, far)
            if reason == "the target is down":
                # Their line strikes at someone already down (scen183's jump-the-watchman, 2026-12-11: ten turns at a
                # watchman out of the fight, and the round never moved): the blow has no one to land on, so they hold
                # and the order moves on.
                await passed()
                return CombatTurnEnvelope(combat_turn=CombatTurn(acted=False, reason=reason))
            if reason == "which target":
                # The line names its action but not whom (run105e, 2026-12-08: Brakka's "at the nearest of them"): the
                # person is asked whom, among the action's own targets, and the turn stays theirs until they answer.
                return CombatTurnEnvelope(
                    combat_turn=CombatTurn(acted=False, reason=reason, choices=list(detail or []))
                )
            if reason == "out of reach":
                # Their line's weapon can't reach whom it aims at (scen184's jump-the-watchman, 2026-12-12): said so,
                # and the turn stays theirs for another action or a target in reach.
                return CombatTurnEnvelope(combat_turn=CombatTurn(acted=False, reason=reason, detail=str(detail)))
            # Their line describes none of the options: the turn stays theirs, for them to say again.
            return CombatTurnEnvelope(combat_turn=CombatTurn(acted=False, reason=reason))
        if pick is None:
            await passed()
            return CombatTurnEnvelope(combat_turn=CombatTurn(acted=False, reason="holds"))
        # A target a move away is approached first: the VTT moves them, then strikes or dashes (d0200cf).
        moving = {"approach": True} if pick.get("approach") else {}
        stakes = attack_stakes(options, str(pick["action_id"]), [str(one) for one in pick["target_ids"]])
        result = await called(
            act,
            requester,
            asked.encounter_id,
            asked.person_id,
            pick["action_id"],
            target_ids=pick["target_ids"],
            **moving,
        )
        await passed()
        chosen: Mapping[str, Any] = next(
            (one for one in options.get("actions") or [] if str(one.get("id")) == str(pick["action_id"])), {}
        )
        return CombatTurnEnvelope(
            combat_turn=CombatTurn(
                acted=True,
                action_id=pick["action_id"],
                action_name=str(chosen.get("name") or "") or None,
                action_kind=str(chosen.get("kind") or "") or None,
                target_ids=pick["target_ids"],
                result=dict(result) if isinstance(result, dict) else None,
                stakes=stakes,
            )
        )

    async def _at_the_fallen(self, requester: str, encounter_id: str, line: str, options: Mapping[str, Any]) -> bool:
        """Whether a line names only fighters already out of the fight (the VTT's encounter_order, is_defeated): by
        name, alias, how the party sees them, or their name's last word ("the watchman" for The Quay Watchman), and
        none of the standing ones it could still strike."""
        from zephyrex.extensions.AbstractExtensionProvider import loaded_ability
        from zephyrex.extensions.ai_chat.MapStep import _named
        from zephyrex.extensions.ai_chat.WikiReads import world_entities_by_id

        order_of = loaded_ability(self.model_registry, "rpg_combat", "encounter_order")
        if order_of is None or not line:
            return False
        try:
            order = await _called(order_of, requester, encounter_id)
        except HTTPException:
            return False
        fighters = [
            one for one in (order or {}).get("combatants") or [] if isinstance(one, dict) and one.get("person_id")
        ]
        found = await asyncio.to_thread(
            world_entities_by_id, self.model_registry, requester, [str(one["person_id"]) for one in fighters]
        )
        about = {str(one.get("id")): one for one in found}

        def named(fighter: Mapping[str, Any]) -> bool:
            entity = about.get(str(fighter["person_id"])) or {}
            name = str(fighter.get("name") or entity.get("name") or "")
            last = name.split()[-1:] if name else []
            aliases = [
                *(entity.get("aliases") or []),
                *([entity["unnamed_as"]] if entity.get("unnamed_as") else []),
                *last,
            ]
            return bool(_named(line, {"name": name, "aliases": aliases, "kind": entity.get("kind")}))

        targets = {str(one.get("person_id")) for one in options.get("targets") or []}
        fallen = [one for one in fighters if one.get("is_defeated") and named(one)]
        standing = [
            one for one in fighters if not one.get("is_defeated") and str(one["person_id"]) in targets and named(one)
        ]
        return bool(fallen) and not standing


def unpicked_turn(whom: Sequence[str], fallen: bool, far: str | None) -> tuple[str, Any]:
    """Why a person's line picked no option, and what goes with it, in the order they are settled: a sure target out of
    reach (far, said so), a line only at the fallen (they hold), a line that names no one surely and has two or more to
    choose from (whom, asked), else a line that describes no action. A sure target is never swapped for a question
    among others (scen199's jump-the-watchman, 2026-12-14: the watchman at 0.97, out of reach, and the GM's question
    offered only those in reach; the blow landed on Corin Ashvale)."""
    if far is not None:
        return "out of reach", far
    if fallen:
        return "the target is down", None
    if len(whom) > 1:
        return "which target", list(whom)
    return "the line describes no action", None


def out_of_reach(
    answers: Mapping[str, Any] | None,
    options: Mapping[str, Any],
    by_action: Mapping[str, str],
    by_target: Mapping[str, str],
) -> str | None:
    """Whom a person's line surely aims at, and with what, when that action can't reach them though they're in the
    fight ("The Quay Watchman, with the Shortsword"); None otherwise. Sure: the decision's target at the line-target
    certainty (contract decide_certainty "Combat: line target")."""
    from zephyrex.extensions.ai_chat.CombatTurn import action_choice, aimable

    chosen = action_choice(answers)
    action_id = by_action.get(str(chosen)) if chosen else None
    aimed = (answers or {}).get("target") or {}
    target = by_target.get(str(aimed.get("choice"))) if aimed.get("choice") else None
    sure = float(CONTRACT["decide_certainty"].get("Combat: line target", 0.0))
    probability = aimed.get("probability")
    if action_id is None or target is None or not isinstance(probability, (int, float)) or float(probability) < sure:
        return None
    action = next((one for one in options.get("actions") or [] if str(one.get("id")) == action_id), None)
    if action is None or not action.get("needs_target") or target in aimable(action):
        return None
    if target not in {str(one.get("person_id")) for one in options.get("targets") or []}:
        return None
    return f"{aimed.get('choice')}, with the {chosen}"


#: How many calm over-checks in a row each running fight has had, shared by every worker.
CALM_READS = SharedMemo("rpgai:combat-calm", ttl=6 * 3600)

#: The most saved lines one telling is read back over.
TELLING_LINES = 12

#: A line that is only a markup fragment ("_Success_", "_Lst_"): no story to read (run105b, chat beda8ccf: two
#: "_Success_" lines read as travelling ended the tavern brawl with no one down).
FRAGMENT = re.compile(r"^[_*]+[\w ]{0,24}[_*]+$")


def _story(row: Any) -> str:
    """A saved line's text when it tells the story: in character (a roll, system or out-of-character line, such as
    "VTT: This turn is not yet complete.", is never read as the fight's end), and not a markup fragment."""
    from zephyrex.extensions.ai_chat.BLL_AI_Chat import shown_text

    if str(getattr(row, "channel", None) or "ic") != "ic":
        return ""
    text = str(shown_text(row)).strip()
    return "" if FRAGMENT.match(text) else text


def only_holds(told: str) -> bool:
    """Whether a telling says nothing but who holds ("The white-haired letter-writer holds."): no read of whether the
    fight is over (combat_turn.$hold_told)."""
    from zephyrex.extensions.ai_chat.CombatTurn import COMBAT

    ending = str(COMBAT["hold_told"])
    lines = [one.strip() for one in told.split("\n") if one.strip()]
    return bool(lines) and all(one.endswith(ending) and "." not in one[: -len(ending)] for one in lines)


def telling(line: Any, rows: Sequence[Any], since: str | None) -> str:
    """The telling a line ends: with ``since`` (the roll it follows), every line after that one up to it, in order;
    the line alone without. One narration is saved as many lines (each speaker's own, the action pass), so its last
    line alone is often a calm tail ("The fire sputters in the damp room"), read as the fight's end (build97's Tavern
    Start, 2026-12-04: twelve encounters ended in round 1 with no one down, and every fork's fight was gone)."""
    if not since:
        return _story(line)
    by_id = {str(one.id): one for one in rows}
    parts: list[str] = []
    current: Any = line
    while current is not None and str(current.id) != since and len(parts) < TELLING_LINES:
        parts.append(_story(current))
        current = by_id.get(str(getattr(current, "parent_id", "") or ""))
    return "\n".join(part for part in reversed(parts) if part)
