# SPDX-License-Identifier: AGPL-3.0-or-later
"""The map following the story, against the case file the lite twin runs too."""

from __future__ import annotations

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.MapStep import (  # type: ignore[import-not-found]
    _named,
    departures,
    group_heads,
    line_leaves,
    map_questions,
    movers,
    new_place_name,
    scene_changed,
    scene_changes,
    scene_questions,
    scene_text,
    seat_place,
)

CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "map-step-cases.json").read_text())


def test_who_moved() -> None:
    assert movers(CASES["items"]) == CASES["movers"]
    assert movers(CASES["no_movement_items"]) == []
    # Carrying something somewhere moves the carrier (scen176: the heron box carried back to the Lantern).
    assert movers(CASES["carry_items"]) == CASES["carry_movers"]


def test_the_questions() -> None:
    questions, picks, fallbacks = map_questions(CASES["movers"], CASES["persons"], CASES["locations"])
    assert (questions, picks, fallbacks) == (CASES["questions"], CASES["picks"], CASES["fallbacks"])


def test_where_the_seat_is() -> None:
    for case in CASES["seat_cases"]:
        place = seat_place(case["seat"], CASES["persons"], CASES["locations"], case["moves"])
        assert place == case["place"], case["name"]


def test_the_banner_marks_a_scene_change_only() -> None:
    # The operator, 2026-11-23: "The location banner marks a scene change in the VTT only".
    assert scene_changed(None, {"id": "s1"})
    assert not scene_changed("s1", {"id": "s1"})
    assert scene_changed("s1", {"id": "s2"})
    assert not scene_changed("s1", None)


@pytest.mark.parametrize("case", CASES["scene_cases"], ids=lambda case: case["name"])
def test_scene_moves(case: dict[str, Any]) -> None:
    # The operator, 2026-11-23: "the DM correctly moves people on the map, triggering their presence updates".
    questions = scene_questions(case["text"], CASES["scene_people"], case["on_scene"], case["seat"])
    assert list(questions) == case["questions"]
    assert scene_changes(case["answers"], questions) == case["changes"]


HESK = {"id": "p-hesk", "name": "Old Hesk", "aliases": []}
TAM = {"id": "p-tam", "name": "Tam Quickfoot", "aliases": []}


def test_a_departure_the_lines_state_is_read_without_a_model() -> None:
    # The live run's GM line (2026-11-24): the decision model said "still here" at 0.97; his token stayed.
    line = (
        "Old Hesk pockets his coin and poles the ferry back across the river into the rain, leaving the party alone "
        "on the mill steps."
    )
    assert departures(line, [HESK, TAM], ["p-hesk", "p-tam"], None) == ["p-hesk"]


def test_a_pronoun_right_after_the_name_counts() -> None:
    line = "Old Hesk spits into the water. He walks off toward the trees without a word."
    assert departures(line, [HESK], ["p-hesk"], None) == ["p-hesk"]


def test_staying_or_refusing_is_no_departure() -> None:
    assert departures("Old Hesk refuses to leave the ferry.", [HESK], ["p-hesk"], None) == []
    assert departures("Old Hesk doesn't walk away; he stays by the post.", [HESK], ["p-hesk"], None) == []


def test_hit_points_left_or_a_left_hand_is_no_departure() -> None:
    # Run101's chaos-corin (chat 0ce6b7af): the VTT's attack line took Brannoc off the scene, though the decision model
    # said "still here" at 0.92, and the fire bolt at him found no foe.
    brannoc = {"id": "p-brannoc", "name": "Brannoc Two-Fists", "aliases": []}
    for line in (
        "Brannoc Two-Fists attacks Fennick Quill (rolled 10): hit, 4 damage; 23 HP left.",
        "Brannoc Two-Fists has 6 hit points left and fights on.",
        "Brannoc Two-Fists swings his left fist and catches the dice man's left shoulder.",
        "Brannoc Two-Fists clutches his left hand.",
    ):
        assert departures(line, [brannoc], ["p-brannoc"], None) == [], line
    assert departures("Brannoc Two-Fists left by the back door.", [brannoc], ["p-brannoc"], None) == ["p-brannoc"]


def test_only_people_on_the_scene_and_never_the_seat() -> None:
    line = "Old Hesk walks away. Tam Quickfoot walks away."
    assert departures(line, [HESK, TAM], ["p-tam"], None) == ["p-tam"]
    assert departures(line, [HESK, TAM], ["p-hesk", "p-tam"], "p-tam") == ["p-hesk"]


def test_a_name_with_a_leading_article_is_matched_without_it() -> None:
    # Live run, 2026-11-24: "The Bloated Drowned Thing" was never matched, so the fight never asked about its foe.
    from zephyrex.extensions.ai_chat.MapStep import _named

    thing = {"id": "t", "name": "The Bloated Drowned Thing", "aliases": []}
    assert _named("A bloated drowned thing heaves itself out of the millrace at me.", thing)
    assert not _named("A drowned man floats past.", thing)


def test_the_first_scene_a_server_sees_for_a_chat_is_no_banner() -> None:
    # The operator, 2026-11-24: "Got another random ass location banner" (after a restart, the first map step).
    from zephyrex.extensions.ai_chat.MapStep import banner_due

    assert not banner_due(None, {"id": "s1"})
    assert not banner_due("s1", {"id": "s1"})
    assert banner_due("s1", {"id": "s2"})


def test_the_town_around_the_tavern_is_offered_only_when_the_line_leaves() -> None:
    # The scenario suite, 2026-11-25 (The Tavern Start): ducking a brawl inside The Leaning Lantern moved Fennick to
    # Harrowgate, the town that holds it, and back, and out again.
    from zephyrex.extensions.ai_chat.MapStep import map_questions

    locations = [
        {"id": "harrowgate", "name": "Harrowgate", "kind": "location", "parent_id": None},
        {"id": "lantern", "name": "The Leaning Lantern", "kind": "location", "parent_id": "harrowgate"},
        {"id": "customs", "name": "Harrowgate Customs House", "kind": "location", "parent_id": "harrowgate"},
    ]
    persons = [{"id": "f", "name": "Fennick Quill", "kind": "person", "location_id": "lantern"}]
    ducking, _picks, _stay = map_questions(
        [{"id": "f", "action": "ducks under the nearest table."}], persons, locations
    )
    offered = ducking["f"]["criteria"] if "f" in ducking else []
    assert "Harrowgate" not in offered
    assert all(not label.startswith("Stay at") or "in Harrowgate" in label for label in offered)
    leaving, _picks, _stay = map_questions(
        [{"id": "f", "action": "leaves the tavern for the street."}], persons, locations
    )
    if "f" in leaving:
        assert any(label.startswith("Stay at The Leaning Lantern, in Harrowgate") for label in leaving["f"]["criteria"])

    # Unless the line names the town (build90's suite, The Haunted Manor: "walks down the drive to Hollin's End").
    naming, _picks, _stay = map_questions(
        [{"id": "f", "action": "walks down the street to Harrowgate proper."}], persons, locations
    )
    assert "Harrowgate" in naming["f"]["criteria"]


def test_a_place_named_outright_is_offered_however_many_are_nearby() -> None:
    # The scenario suite, 2026-11-25 (The Split Antler): "walks into the Wading Crow" from a region with seven
    # sibling regions offered stay and those seven (max_options 8), and no Wading Crow.
    region = [
        {"id": "land", "name": "The Vale", "parent_id": None},
        {"id": "pass", "name": "North Pass Region", "parent_id": "land"},
    ]
    siblings = [{"id": f"r{n}", "name": f"Region {n}", "parent_id": "land"} for n in range(9)]
    crow = [{"id": "crow", "name": "The Wading Crow", "parent_id": "r8"}]
    locations = [*region, *siblings, *crow]
    persons = [{"id": "pc", "name": "Dingus", "location_id": "pass"}]
    moving = [{"id": "pc", "action": "Dingus walks into the Wading Crow and leans on the bar."}]
    _questions, picks, _fallbacks = map_questions(moving, persons, locations)
    assert "crow" in picks["pc"].values()
    assert list(picks["pc"].values())[:2] == ["pass", "crow"]


def test_a_monster_group_is_named_by_its_head_noun() -> None:
    # The build83 suite (2026-11-27): the story's goblins never matched "Hollowroot Goblins", so the ambush's foes
    # were never asked onto the scene and the fight had no one to strike.
    goblins = {"id": "g", "name": "Hollowroot Goblins", "person_kind": "monster"}
    assert group_heads(goblins) == ["goblins", "goblin"]
    text = "Three goblins burst from the ditch; a goblin cuts the lead horse loose."
    assert "scene_g" in scene_questions(text, [goblins], [], None)
    assert "scene_g" in scene_questions("A goblin shrieks from the trees.", [goblins], [], None)


def test_a_band_of_people_is_named_by_its_head_noun() -> None:
    # Run100's ysolde (2026-12-05): "The rivermen move forward as one, cudgels raised" never named the npc group
    # "Ysolde's Rivermen", so the fight never asked about them and they stood with the party.
    rivermen = {"id": "r", "name": "Ysolde's Rivermen", "person_kind": "npc"}
    assert group_heads(rivermen) == ["rivermen", "riverman"]
    assert _named("The rivermen move forward as one, cudgels raised.", rivermen)
    assert _named("A riverman swings his cudgel.", rivermen)
    boatmen = {"id": "m", "name": "The Magistrate\u2019s Boatmen", "person_kind": "npc"}
    assert group_heads(boatmen) == ["boatmen", "boatman"]
    assert group_heads({"id": "w", "name": "The Wet-Cloaked Guards", "person_kind": "npc"}) == ["guards", "guard"]
    assert group_heads({"id": "c", "name": "The Countess", "person_kind": "npc"}) == []
    assert group_heads({"id": "e", "name": "", "person_kind": "npc"}) == []
    assert group_heads({"id": "e", "person_kind": "monster"}) == []


def test_a_named_person_gets_no_head_noun() -> None:
    brannoc = {"id": "b", "name": "Brannoc Two-Fists", "person_kind": "npc"}
    assert group_heads(brannoc) == []
    assert group_heads({"id": "s", "name": "Snikkit", "person_kind": "monster"}) == []
    assert scene_questions("Three goblins burst from the ditch.", [brannoc], [], None) == {}


def test_a_line_leaves_only_by_a_whole_exit_phrase() -> None:
    for case in CASES["leave_cases"]:
        assert line_leaves(case["line"]) is case["leaves"], case["line"]


def test_each_place_offered_is_said_with_what_the_world_says_of_it() -> None:
    # scen106, 2026-12-09 (The Tavern Start, chaos-freeform): "slips into the strongroom and lifts the heron box" moved
    # Pip to the Old Library Undercroft, offered as three bare names, though the Customs House he was in holds the
    # strongroom and the undercroft lies under it. A place the world says nothing of is said by its name.
    from zephyrex.extensions.ai_chat.MapStep import map_questions

    customs = "A squat stone building on the quay, with a locked strongroom at the back."
    undercroft = "The lowest rooms of the old river library, under the Customs House strongroom floor."
    locations = [
        {"id": "harrowgate", "name": "Harrowgate", "parent_id": None, "summary": ""},
        {"id": "customs", "name": "Harrowgate Customs House", "parent_id": "harrowgate", "summary": customs},
        {"id": "undercroft", "name": "Old Library Undercroft", "parent_id": "customs", "summary": undercroft},
        {"id": "lantern", "name": "The Leaning Lantern", "parent_id": "harrowgate"},
    ]
    persons = [{"id": "pip", "name": "Pip the Unwise", "location_id": "customs"}]
    moving = [{"id": "pip", "action": "slips into the strongroom and lifts the heron box."}]
    questions, picks, _fallbacks = map_questions(moving, persons, locations)
    criteria = questions["pip"]["criteria"]
    assert criteria["Stay at Harrowgate Customs House, in Harrowgate"] == customs
    assert criteria["Old Library Undercroft"] == undercroft
    if "The Leaning Lantern" in criteria:
        assert criteria["The Leaning Lantern"] == "The Leaning Lantern"
    assert set(criteria) == set(picks["pip"])


@pytest.mark.parametrize("case", CASES["sure_cases"], ids=[case["name"] for case in CASES["sure_cases"]])
def test_a_mover_goes_only_on_a_confident_call(case: dict[str, Any]) -> None:
    from zephyrex.extensions.ai_chat.MapStep import sure_moves

    assert sure_moves(case["answers"], CASES["picks"], case["level"], case.get("questions")) == case["sure"]


def test_a_place_the_story_names_that_the_world_lacks_is_found_by_its_name() -> None:
    # The operator's Missing Merchant, 2026-12-13: "We need the same location creation logic as character creation".
    known = ["Halloway House", "Halloway Spice House", "Dock tavern", "Inspector Mira Kettle", "Delphine Halloway"]
    told = (
        "The fog swallows the sound of footsteps as you make your way down the Halloway's front steps.\n"
        "The Copper Kettle tavern squats at the corner, its windows glowing."
    )
    said = "The Copper Kettle tavern squats at the corner, its windows glowing."
    assert new_place_name(told, known) == ("The Copper Kettle", said)
    # Only the kind of place said: it is named by that.
    skips = "Quentin skips towards the tavern."
    assert new_place_name(skips, known) == ("The Tavern", skips)
    # A place the world has, or a person's name, is never a new one; nor is a sentence's first word.
    assert new_place_name("Mira walks back to Halloway House.", known) is None
    # Set beside a kind of place, or gone into (scen195's the-copper-kettle fork, 2026-12-13).
    ducks = "Fennick Quill ducks into The Copper Kettle, a narrow tavern two streets over."
    assert new_place_name(ducks, [*known, "Fennick Quill"]) == ("The Copper Kettle", ducks)
    assert new_place_name("Brakka heads into Gullet Lane.", known) == ("Gullet Lane", "Brakka heads into Gullet Lane.")
    # Someone's thing is no place, and a part of a place is none either (scen195, 2026-12-13).
    assert new_place_name("The lock refuses to yield to Fennick's tools.", known, generic=False) is None
    creeps = "Fennick Quill creeps along the wall to the warehouse doors."
    assert new_place_name(creeps, [*known, "Fennick Quill"]) is None
    # A kind of place with a word or two before it.
    assert new_place_name("They make for a narrow tavern.", known) == ("The Tavern", "They make for a narrow tavern.")
    assert new_place_name("Fog rolls in off the harbour.", ["The Harbour"]) is None


def test_an_unsure_mover_goes_to_a_place_their_line_names_or_out_when_surely_gone() -> None:
    # The operator's Missing Merchant, 2026-12-13: Quentin never left Halloway House, and Mira stayed beside him.
    from zephyrex.extensions.ai_chat.MapStep import unsure_moves

    new = "Somewhere not listed: a new place the story names"
    picks = {"q": {"Stay at Halloway House": "house", "Halloway Spice House": "spice", new: "\u0000new-place"}}
    stay = {"q": "house"}
    sprint = {
        "q": {"choice": new, "probability": 0.46, "scores": {new: 0.46, "Stay at Halloway House": 0.08}},
    }
    # "Sprints through the door": no place named, a new place well over staying.
    assert unsure_moves(sprint, {}, picks, stay, {"q": "Sprints through the door"}, new) == sprint
    # "Approaches the spice house": the place the line names, whatever the decider leant to.
    approach = unsure_moves(sprint, {}, picks, stay, {"q": "Approaches the spice house"}, new)
    assert approach == {"q": {"choice": "Halloway Spice House", "probability": 1.0}}
    # A new place no surer than staying: they stay.
    close = {"q": {"choice": new, "probability": 0.4, "scores": {new: 0.4, "Stay at Halloway House": 0.35}}}
    assert unsure_moves(close, {}, picks, stay, {"q": "walks over"}, new) == {}
    # A sure answer stands as it is.
    sure = {"q": {"choice": "Stay at Halloway House", "probability": 0.9}}
    assert unsure_moves(sure, sure, picks, stay, {"q": "Approaches the spice house"}, new) == sure


def test_a_sure_new_place_never_outweighs_a_listed_place_the_line_names() -> None:
    # scen200's back-to-the-lantern, 2026-12-14: the new place at 0.69 over The Leaning Lantern at 0.15 made a place
    # called "Leaning Lantern's" from "to the Leaning Lantern's cellar".
    from zephyrex.extensions.ai_chat.MapStep import new_place_name, unsure_moves

    new = "Somewhere not listed: a new place the story names"
    picks = {
        "f": {"Stay at Harrowgate Customs House": "customs", "The Leaning Lantern": "lantern", new: "\u0000new-place"}
    }
    stay = {"f": "customs"}
    line = (
        "Fennick Quill tucks the lockbox under his coat and heads back through the alley"
        " to the Leaning Lantern's cellar."
    )
    sure = {"f": {"choice": new, "probability": 0.69, "scores": {new: 0.69, "The Leaning Lantern": 0.15}}}
    assert unsure_moves(sure, sure, picks, stay, {"f": line}, new) == {
        "f": {"choice": "The Leaning Lantern", "probability": 1.0}
    }
    # A sure new place with no listed place in the line still stands.
    assert unsure_moves(sure, sure, picks, stay, {"f": "slips out into the rain"}, new) == sure
    # And a known place said with no article, as an owner, is never a new one.
    known = ["The Leaning Lantern", "Harrowgate Customs House"]
    assert new_place_name(line, known, generic=False) is None
    # Nor is a kind of place a known one owns.
    assert new_place_name("The Leaning Lantern's cellar doors loom ahead.", known) is None


@pytest.mark.parametrize("case", CASES["arrived_cases"], ids=[case["name"] for case in CASES["arrived_cases"]])
def test_a_mover_already_where_their_line_takes_them_is_asked_nothing(case: dict[str, Any]) -> None:
    # scen198: the seat's walk to the Customs House, asked again after it landed, sent them back to the Lantern.
    questions, _picks, _fallbacks = map_questions(case["movers"], case["persons"], CASES["locations"])
    assert sorted(questions) == case["asked"]


def test_the_scene_step_reads_no_roll_lines() -> None:
    # scen198's described: the roll lines named everyone in the fight ("Garrow Venn has not acted yet this round"),
    # so all 11 were asked whether they had left, and the call took 15 to 23 s (Self Hosted AI's replay).
    turns = [
        {"channel": "ic", "content": "Garrow Venn shoves the landlady back into the bar."},
        {"channel": "roll", "content": "Delia Marsh holds. Garrow Venn has not acted yet this round."},
        {"channel": "ic", "content": "Tobin Reddle slips out the back door."},
    ]
    text = scene_text(turns)
    assert "Delia" not in text and "Tobin Reddle slips out" in text
    people = [
        {"id": "d", "name": "Delia Marsh"},
        {"id": "t", "name": "Tobin Reddle"},
        {"id": "g", "name": "Garrow Venn"},
    ]
    assert set(scene_questions(text, people, ["d", "t", "g"], "g")) == {"scene_t"}


def test_a_move_the_line_names_is_made_however_unsure_the_decider() -> None:
    # scen203, 2026-12-14: "goes the three streets down to the Customs House on the quay" chose the Customs House at
    # 0.42; sure_moves kept it for the name, then tick_moves' world_tick certainty of 0.5 dropped it, and the seat
    # stayed at the Lantern. The whole chain the route runs: sure_moves, unsure_moves, tick_moves.
    from zephyrex.extensions.ai_chat.MapStep import sure_moves, unsure_moves
    from zephyrex.extensions.ai_chat.WorldTick import tick_moves  # type: ignore[import-not-found]

    new = "Somewhere not listed: a new place the story names"
    stay = "Stay at The Leaning Lantern, in Harrowgate"
    picks = {"fennick": {stay: "lantern", "Harrowgate Customs House": "customs"}}
    action = "walks out into the rain with the others and goes the three streets down to the Customs House on the quay."
    questions = {"fennick": {"instructions": f"After this, where is Fennick Quill? {action} Pick the place, or stay."}}
    answers = {
        "fennick": {
            "choice": "Harrowgate Customs House",
            "probability": 0.42,
            "scores": {"Harrowgate Customs House": 0.42, stay: 0.39, new: 0.19},
        }
    }
    sure = sure_moves(answers, picks, 0.65, questions)
    chosen = unsure_moves(answers, sure, picks, {"fennick": "lantern"}, {"fennick": action}, new)
    moves = tick_moves(chosen, picks, {"fennick": "lantern"}, [{"id": "fennick", "location_id": "lantern"}])
    assert moves == [{"person_id": "fennick", "from": "lantern", "to": "customs"}]
