# SPDX-License-Identifier: AGPL-3.0-or-later
"""Story checks (the operator, 2026-11-28): which checks a line calls for, their questions, what the answers give."""

from __future__ import annotations

from typing import Any

import pytest
from zephyrex.extensions.ai_chat.BLL_AI_StoryCheck import (  # type: ignore[import-not-found]
    place_now,
    seat_place_name,
    sheet_facts,
    shifted,
)
from zephyrex.extensions.ai_chat.StoryChecks import (  # type: ignore[import-not-found]
    NONE,
    STORY,
    applicable,
    clue_lines,
    item_in_line,
    item_reason,
    options_of,
    round_rolls,
    spoken_entrance,
    story_questions,
    story_state,
    story_verdicts,
    theft_notes,
    tone_of,
    voice_problem,
    voice_question,
)


def _ctx(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "line": "Brakka hefts her warhammer.",
        "speaker_id": "brakka",
        "speaker_name": "Brakka",
        "role": "ai",
        "narration": False,
        "sheet": {"hp": 12, "hp_max": 12, "conditions": [], "gear": [{"id": "g1", "name": "Warhammer"}]},
        "in_combat": False,
        "tests": [],
        "items_here": [],
        "clock": None,
        "place": "The Leaning Lantern",
        "rolls": [],
        "recent": [],
        "objectives": [],
        "clues": [],
        "secrets": [],
        "tone": "",
        "off_scene": [],
        "present": [],
        "round": 0,
        "flow": False,
    }
    return {**base, **over}


def test_a_hurt_character_is_checked_against_their_wounds_and_an_unhurt_one_is_not() -> None:
    hurt = _ctx(sheet={"hp": 3, "hp_max": 12, "conditions": [], "gear": []})
    assert "wounds" in applicable(hurt)
    assert "wounds" not in applicable(_ctx())
    assert "wounds" in applicable(_ctx(sheet={"hp": 12, "hp_max": 12, "conditions": ["prone"], "gear": []}))


def test_the_persons_own_line_gets_no_problem_checks_only_events() -> None:
    mine = _ctx(role="person", sheet={"hp": 1, "hp_max": 12, "conditions": [], "gear": []}, line="I drink the tonic.")
    assert "wounds" not in applicable(mine)
    assert "inventory" not in applicable(mine)


def test_item_words_check_the_inventory_and_spending_words_ask_which_item() -> None:
    drinks = _ctx(line="Brakka drinks a potion and draws her axe.")
    keys = applicable(drinks)
    assert "inventory" in keys and "item_use" in keys
    assert options_of("item_use", drinks) == ["Warhammer", NONE]


def test_picking_up_needs_items_lying_here() -> None:
    grab = _ctx(line="Brakka grabs the lantern from the bar.")
    assert "pickup" not in applicable(grab)
    assert "pickup" in applicable({**grab, "items_here": [{"id": "i1", "name": "Lantern"}]})


def test_the_surroundings_in_a_fight_ask_for_a_test() -> None:
    athletics = [{"id": "athletics", "name": "Athletics"}]
    swing = _ctx(line="Brakka kicks the table over onto the dockhand.", in_combat=True, tests=athletics)
    assert "environment" in applicable(swing)
    assert "environment" not in applicable({**swing, "in_combat": False})


def test_narration_and_flow_checks_fire_where_they_belong() -> None:
    told = _ctx(
        narration=True,
        speaker_id=None,
        speaker_name="The GM",
        line="By dawn the road is empty.",
        off_scene=[{"id": "g", "name": "Hollowroot Goblins"}],
    )
    keys = applicable(told)
    assert {"scene_end", "entrances", "time_passing", "place_time"} <= set(keys)
    flow = _ctx(round=6, flow=True, present=[{"id": "a", "name": "A"}, {"id": "b", "name": "B"}])
    assert "stall" in applicable(flow)
    assert "spotlight" not in applicable(flow)
    assert "spotlight" in applicable({**flow, "round": 4})


def test_questions_are_filled_from_the_records_and_the_state_is_the_line() -> None:
    hurt = _ctx(sheet={"hp": 3, "hp_max": 12, "conditions": ["prone"], "gear": []})
    asked = story_questions(["wounds"], hurt)
    assert "3/12 hit points and is prone" in asked["wounds"]["instructions"]
    assert asked["wounds"]["criteria"] == ["it fits how hurt they are", "it ignores their wounds or condition"]
    assert story_state(hurt, ["wounds"]) == "Brakka: Brakka hefts her warhammer."


def test_verdicts_give_problems_and_events_only_when_sure() -> None:
    hurt = _ctx(sheet={"hp": 3, "hp_max": 12, "conditions": [], "gear": [{"id": "g1", "name": "Warhammer"}]})
    answers = {
        "wounds": {"choice": "it ignores their wounds or condition", "probability": 0.9},
        "item_use": {"choice": "Warhammer", "probability": 0.4},
    }
    found = story_verdicts(answers, ["wounds", "item_use"], hurt)
    assert [problem["check"] for problem in found["problems"]] == ["wounds"]
    assert found["events"] == []
    sure = story_verdicts({"item_use": {"choice": "Warhammer", "probability": 0.95}}, ["item_use"], hurt)
    assert sure["events"] == [{"check": "item_use", "name": "Warhammer", "id": "g1"}]


def test_time_attitudes_scene_end_and_stall_events() -> None:
    ctx = _ctx(round=6, flow=True)
    answers = {
        "time_passing": {"choice": "a long rest", "probability": 0.9},
        "dispositions": {"choice": "colder", "probability": 0.8},
        "scene_end": {"choice": "yes", "probability": 0.7},
        "stall": {"choice": "it goes in circles", "probability": 0.8},
    }
    events = story_verdicts(answers, list(answers), ctx)["events"]
    assert {"check": "time_passing", "minutes": 480, "rest": "a long rest"} in events
    assert {"check": "dispositions", "person_id": "brakka", "change": "colder"} in events
    assert {"check": "scene_end"} in events
    assert any(event["check"] == "stall" and event["nudge"] for event in events)


def test_how_much_time_a_line_passes_is_asked_with_what_each_answer_means() -> None:
    # scen200 (2026-12-14): a bare "hours" read 0.48 on a walk down a street, and the clock ran six hours in one scene.
    asked = story_questions(["time_passing"], _ctx())["time_passing"]
    assert list(asked["criteria"]) == options_of("time_passing", _ctx())
    assert all(asked["criteria"].values())
    assert "as it happens" in asked["criteria"]["no time"]


def test_clues_and_tone_come_from_the_scenarios_own_documents() -> None:
    documents = [
        {
            "title": "The Tavern Start: GM Secrets",
            "text": "## Clues\n- The heron ring is Ysolde's.\n- Mud on her boots.\n## Other\n- not a clue",
        },
        {"title": "Framing", "text": "Premise\nA brawl.\nTone\nGritty, wry, rain-soaked."},
    ]
    assert clue_lines(documents) == ["The heron ring is Ysolde's.", "Mud on her boots."]
    assert tone_of(documents) == "Gritty, wry, rain-soaked."


def test_a_sheet_reads_hit_points_the_fights_first_and_gear() -> None:
    sheet = {
        "resources": [
            {"slug": "hit_points", "name": "Hit Points", "value": 7},
            {"slug": "hit_points_max", "name": "Max HP", "value": 12},
        ],
        "gear": [{"id": "g", "name": "Rope"}, {"id": "x", "name": ""}],
    }
    assert sheet_facts(sheet) == {"hp": 7.0, "hp_max": 12.0, "conditions": [], "gear": [{"id": "g", "name": "Rope"}]}
    assert sheet_facts(sheet, {"hp": 2, "hp_max": 12})["hp"] == 2
    assert sheet_facts(None) is None


def test_attitudes_move_one_step_and_stop_at_the_ends() -> None:
    assert shifted("neutral", "warmer") == "friendly"
    assert shifted("hostile", "colder") == "hostile"
    assert shifted("unknown", "colder") == "wary"


def test_a_problem_counts_by_its_own_score_even_when_not_chosen() -> None:
    # The story lab (2026-11-28): d1 leaned toward a revealed secret at 0.21-0.46 without choosing it.
    ctx = _ctx(secrets=["Ysolde runs the smugglers."])
    secret = "it reveals a secret"
    leaning = {"knowledge": {"choice": "no secret", "probability": 0.7, "scores": {"no secret": 0.7, secret: 0.3}}}
    assert [problem["check"] for problem in story_verdicts(leaning, ["knowledge"], ctx)["problems"]] == ["knowledge"]
    calm = {"knowledge": {"choice": "no secret", "probability": 0.95, "scores": {"no secret": 0.95, secret: 0.05}}}
    assert story_verdicts(calm, ["knowledge"], ctx)["problems"] == []


def test_a_sheets_state_gives_hit_points_and_conditions() -> None:
    # VTT 3a8444d: character_sheet's state carries hit points between fights, and conditions.
    sheet = {"state": {"hp": 4, "hp_max": 11, "conditions": ["Prone"]}, "resources": [], "gear": []}
    assert sheet_facts(sheet) == {"hp": 4.0, "hp_max": 11.0, "conditions": ["Prone"], "gear": []}


def test_a_round_reads_only_its_own_rolls() -> None:
    # Build85's suite: a settled Strength test was every later line's "last roll".
    history = [
        {"role": "character", "speaker_character_id": "ilsa", "channel": "ic", "content": "I shove the goblin off."},
        {"role": "system", "channel": "roll", "content": "Torvald: Strength. Rolled 17 against 15: succeeds."},
        {"role": "narrator", "channel": "ic", "content": "The goblins hesitate."},
        {"role": "character", "speaker_character_id": "ilsa", "channel": "ic", "content": "I kneel by Garret."},
        {"role": "narrator", "channel": "ic", "content": "He weeps."},
    ]
    assert round_rolls(history, "ilsa", 4) == []
    rolled = [*history, {"role": "system", "channel": "roll", "content": "Ilsa: Insight. Rolled 9 against 12: fails."}]
    assert round_rolls(rolled, "ilsa", 4) == ["Ilsa: Insight. Rolled 9 against 12: fails."]
    # The GM's seat: the person's own lines (role user) start the round.
    gm = [{"role": "user", "channel": "ic", "content": "The door bursts open."}, *rolled[-1:]]
    assert round_rolls(gm, None, 4) == ["Ilsa: Insight. Rolled 9 against 12: fails."]


def test_thefts_become_the_narrators_reminders() -> None:
    # The operator, 2026-11-29: item ownership modelled so theft is reacted to.
    state = {
        "thefts": [
            {"thief": "Fennick Quill", "item": "Tankard", "owner": "Brannoc", "seen": True},
            {"thief": "Fennick Quill", "item": "Ledger", "owner": "Ysolde Varrin", "seen": False},
        ]
    }
    assert theft_notes(state) == [
        {"kind": "reminder", "text": "Fennick Quill took Tankard, Brannoc's, without leave (Brannoc saw it)."},
        {"kind": "reminder", "text": "Fennick Quill took Ledger, Ysolde Varrin's, without leave (unnoticed so far)."},
    ]
    assert theft_notes(None) == []


def test_a_line_ending_someone_the_vtt_has_standing_is_checked() -> None:
    # build94b's suite, Through the Old Woods: the hag dissolved into the forest at 38 hit points.
    hag = [{"id": "nettle", "name": "Granny Nettle"}]
    told = _ctx(
        narration=True,
        speaker_id=None,
        speaker_name="The GM",
        line="The last of Mother Nettlewick dissolves into the forest floor.",
        in_combat=True,
        standing=hag,
    )
    assert "standing" in applicable(told)
    assert "standing" not in applicable({**told, "in_combat": False})
    assert "standing" not in applicable({**told, "standing": []})
    assert "standing" not in applicable({**told, "line": "The blade bites into her shoulder."})
    assert "standing" not in applicable({**told, "role": "person"})
    # scen188, 2026-12-12: a miss, then the Quay Watchman "lies still, unconscious" at full hit points.
    assert "standing" in applicable({**told, "line": "The Quay Watchman lies still, unconscious."})
    asked = story_questions(["standing"], told)
    assert "Granny Nettle on their feet" in asked["standing"]["instructions"]
    answer = {"standing": {"choice": "it ends one of them before the game has", "probability": 0.9}}
    assert [one["check"] for one in story_verdicts(answer, ["standing"], told)["problems"]] == ["standing"]


def test_the_inventory_reason_names_the_thing_they_dont_carry() -> None:
    # The operator, 2026-12-11: "It should also tell me what the item in question is" (Mira Kettle's notebook).
    assert item_reason(_ctx(), "Book") == "Brakka uses Book, which they don't carry (they carry: Warhammer)."


def test_with_the_flow_checks_the_line_asked_about_stands_apart() -> None:
    # The operator's Missing Merchant, 2026-12-13: "Your continuity checks are broken": the line sat unmarked among the
    # recent ones, and every question read the whole window.
    line = "Brakka: Brakka hefts her warhammer."
    ctx = _ctx(recent=["Quentin: Quentin draws his knife.", line])
    assert story_state(ctx, ["inventory", "stall"]).split("\n") == [
        STORY["earlier_label"],
        "Quentin: Quentin draws his knife.",
        "",
        STORY["line_label"],
        line,
    ]


def test_the_place_check_holds_a_line_to_a_place_only_while_the_story_names_it() -> None:
    # The operator's Missing Merchant, 2026-12-13: the party walked to a tavern the world didn't have, and every later
    # line was checked against Halloway House.
    tavern = ["Mira drinks in the tavern."] * STORY["place_window"]
    left = ["In the parlour of Halloway House, Delphine waits.", *tavern]
    assert place_now("Halloway House", left) is None
    assert place_now("Halloway House", ["Mira walks back into Halloway House."]) == "Halloway House"
    world = [
        {"id": "q", "kind": "person", "name": "Quentin", "location_id": "t"},
        {"id": "t", "kind": "location", "name": "The Copper Kettle"},
    ]
    assert seat_place_name(world, "q") == "The Copper Kettle"
    assert seat_place_name(world, None) is None


@pytest.mark.parametrize(
    ("line", "item"),
    [
        ("Mira pulls out her brass spyglass and sweeps the docks.", "her brass spyglass"),
        ("Inspector Mira Kettle draws a pistol from her coat.", "a pistol"),
        ("Mira unlocks the door with a silver key.", "a silver key"),
        ("Mira lights a cigarette.", "a cigarette"),
        ("Mira opens.", None),
        ("Mira watches the door.", None),
    ],
)
def test_the_item_a_line_uses_is_named_in_its_own_words(line: str, item: str | None) -> None:
    # The operator, 2026-12-13: the warning "still doesn't say what the item is" when no campaign kind matched it.
    assert item_in_line(line) == item


def test_whose_words_a_line_is_is_asked_among_those_present_and_another_flags_it() -> None:
    # The operator, 2026-12-13: Mira's stance saved as the Barkeep's line.
    ctx: dict[str, Any] = {
        "role": "ai",
        "narration": False,
        "speaker_name": "The Barkeep",
        "present": [{"id": "m", "name": "Inspector Mira Kettle"}, {"id": "b", "name": "The Barkeep"}],
        "line": 'The Barkeep (to everyone): "Enough. We investigate."',
        "recent": ['Inspector Mira Kettle (to everyone): "We are NOT stabbing anyone."'],
    }
    asked = voice_question(ctx)
    assert asked is not None
    state, questions = asked
    assert state.endswith('"Enough. We investigate."')
    assert questions["voice"]["criteria"] == ["The Barkeep", "Inspector Mira Kettle"]
    hers = voice_problem({"voice": {"choice": "Inspector Mira Kettle", "probability": 0.82}}, ctx)
    assert hers == {"check": "voice", "reason": "This reads as Inspector Mira Kettle's words, not The Barkeep's."}
    assert voice_problem({"voice": {"choice": "Inspector Mira Kettle", "probability": 0.6}}, ctx) is None
    assert voice_problem({"voice": {"choice": "The Barkeep", "probability": 0.9}}, ctx) is None
    assert voice_question({**ctx, "role": "person"}) is None
    assert voice_question({**ctx, "present": [{"id": "b", "name": "The Barkeep"}]}) is None


def test_the_last_roll_is_what_it_came_to_never_the_outcomes_stated_before_it() -> None:
    # The operator's Missing Merchant, 2026-12-13: shown "Success: ... picks the lock" beside the failed result, the
    # check called "the lock disengages" consistent.
    history = [
        {"role": "character", "speaker_character_id": "q", "channel": "ic", "content": "Quentin jimmies the lock."},
        {
            "role": "system",
            "channel": "roll",
            "content": "Mira tries to Pick the lock: Dexterity, DC 15. Success (15 or more): Mira picks the lock.",
        },
        {"role": "system", "channel": "roll", "content": "Mira: Dexterity. Rolled 8 (6 on the die) against 15: fails."},
        {"role": "system", "channel": "roll", "content": "Sister Maelis Varn holds."},
    ]
    assert round_rolls(history, "q", 4) == ["Mira: Dexterity. Rolled 8 (6 on the die) against 15: fails."]


def test_the_speakers_hit_points_come_from_the_fight() -> None:
    # Zephyrex VTT f2b3600: current_encounter's combatants carry hp, so the check no longer reads the speaker's combat
    # options for them (probe198: that read was 7.7 s a call in scen198's Lantern fight).
    from zephyrex.extensions.ai_chat.BLL_AI_StoryCheck import fight_hp

    fight = {"combatants": [{"person_id": "p-a", "hp": 3, "hp_max": 32}, {"person_id": "p-b", "hp": 9, "hp_max": 9}]}
    assert fight_hp(fight, "p-a") == {"hp": 3, "hp_max": 32}
    assert fight_hp(fight, "p-c") is None and fight_hp(None, "p-a") is None and fight_hp(fight, None) is None


def test_a_line_of_someone_off_the_scene_is_their_entrance() -> None:
    # scen201's Tavern Start, 2026-12-14: the grey-hooded woman spoke in the cellar, never placed there, and at dawn she
    # walked in from the alley a second time.
    off = [{"id": "ysolde", "name": "Ysolde Varrin"}]
    assert spoken_entrance("ysolde", False, off) == "ysolde"
    # Someone already here, the seat's own line, and narration move no one.
    assert spoken_entrance("mags", False, off) is None
    assert spoken_entrance("ysolde", True, off) is None
    assert spoken_entrance(None, False, off) is None
