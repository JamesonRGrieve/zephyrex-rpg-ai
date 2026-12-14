# SPDX-License-Identifier: AGPL-3.0-or-later
"""The figures a line addresses or approaches who aren't people yet, against the case file the lite twin runs too."""

from __future__ import annotations

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.NpcAuthor import (  # type: ignore[import-not-found]
    NPC_AUTHOR,
    attackers,
    beat_tag,
    credited_speaker,
    known_people,
    npc_figures,
    npc_writing,
    speaking_figures,
)
from zephyrex.extensions.ai_chat.Reformat import prose_parts  # type: ignore[import-not-found]

CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "npc-author-cases.json").read_text())


@pytest.mark.parametrize("case", CASES["cases"], ids=[case["name"] for case in CASES["cases"]])
def test_the_figures_a_line_meets(case: dict[str, Any]) -> None:
    assert npc_figures(case["line"], CASES["people"], CASES["places"]) == case["figures"]


def test_a_creature_the_line_brings_in_to_fight_is_a_figure() -> None:
    # Live run, 2026-11-24: authored nothing, so the fight had no foe and no target.
    line = "A bloated drowned thing heaves itself out of the millrace at me. I draw my sword and strike at it."
    found = npc_figures(line, [{"id": "brenna", "name": "Brenna Ashdown"}])
    assert [one["role"] for one in found] == ["bloated drowned thing"]
    # Not in a line that fights no one.
    assert npc_figures("A gull drops onto the post.", [{"id": "brenna", "name": "Brenna Ashdown"}]) == []


def test_a_creature_the_gm_brings_in_mid_sentence_is_a_figure() -> None:
    # Live run, 2026-11-24 (prod): the GM's own fight line authored nothing, so only Tam was in the fight.
    line = (
        "As the ferry bumps the mill steps, a bloated drowned thing heaves itself out of the water at Tam. "
        "Roll initiative!"
    )
    found = npc_figures(line, [{"id": "tam", "name": "Tam Quickfoot"}])
    assert [one["role"] for one in found] == ["bloated drowned thing"]
    assert npc_figures("The rain eases, a cold wind comes off the river.", [{"id": "tam", "name": "Tam"}]) == []


def test_whoever_the_line_brings_in_to_attack_is_an_attacker() -> None:
    # build56: the drowned thing, asked, came out friendly, and the seat had no one to strike.
    people = [
        {"id": "thing", "name": "The Bloated Drowned Thing"},
        {"id": "hesk", "name": "Old Hesk"},
        {"id": "tam", "name": "Tam Quickfoot"},
    ]
    line = "As the ferry bumps the mill steps, a bloated drowned thing heaves itself out of the water at Tam."
    assert attackers(line + " Roll initiative!", people) == ["thing"]
    # The seat's line as saved, its speaker's name first (build60's live run: the creature came out friendly).
    saved = "Brenna Ashdown A bloated drowned thing heaves itself out of the millrace at me. I strike at it."
    assert attackers(saved, [*people, {"id": "bren", "name": "Brenna Ashdown"}]) == ["thing"]
    # A line that fights no one makes no attacker.
    assert attackers("A bloated drowned thing drifts past the ferry, face down.", people) == []


def test_a_figure_an_authored_person_already_is_isnt_someone_new() -> None:
    # The scenario suite, 2026-11-25 (chat 5942a1f3): "nods to the suit of plate" offered "the suit" as a new person
    # beside the authored The Watchful Suit; and someone the party sees as "a woman in a grey hood" is her.
    people = [
        {"id": "suit", "name": "The Watchful Suit"},
        {"id": "siora", "name": "Siora", "unnamed_as": "a woman in a grey hood"},
    ]
    assert npc_figures("Seraphine Dusk nods to the suit of plate at the top of the stairs.", people) == []
    assert npc_figures("Seraphine Dusk walks up to the woman by the fire.", people) == []
    assert [one["role"] for one in npc_figures("Seraphine Dusk walks up to the barkeep.", people)] == ["barkeep"]


def test_the_people_already_in_the_story_are_listed_by_name_and_description() -> None:
    # The operator, 2026-11-26: the Leaning Lantern had a Barkeep and a The Barkeep; the check needs the people listed.
    known = [
        {"id": "a", "name": "Antler", "unnamed_as": "a dwarf barkeep"},
        {"id": "b", "name": "Ysolde Varrin", "unnamed_as": "a woman in a grey hood"},
        {"id": "c", "name": "Fennick Quill"},
        {"id": "a", "name": "Antler", "unnamed_as": "a dwarf barkeep"},
    ]
    assert known_people(known) == "Antler (a dwarf barkeep); Ysolde Varrin (a woman in a grey hood); Fennick Quill"
    assert known_people([]) == "no one"


def test_the_check_offers_another_name_for_someone_already_in_the_story() -> None:
    assert NPC_AUTHOR["known"] == "another name for someone already in the story"
    assert "{{known}}" in NPC_AUTHOR["question"] and "{{people}}" in NPC_AUTHOR["known_list"]


def test_an_authored_person_is_written_with_how_the_party_sees_them_and_their_gender() -> None:
    # The operator, 2026-12-01: an authored barkeep talked as "A stranger", with no description.
    answer = (
        'Here: {"summary": "The Leaning Lantern\'s barkeep", "description": "Broad and tired.",'
        ' "personality": "Gruff.", "motive": "Keep the peace.", "voice": "Short, flat",'
        ' "unnamed_as": "a weary barkeep", "gender": "man"}'
    )
    fields = npc_writing(answer)
    assert fields["unnamed_as"] == "a weary barkeep" and fields["gender"] == "man"
    assert npc_writing("Just a barkeep.") == {
        "summary": "Just a barkeep.",
        "description": "",
        "personality": "",
        "motive": "",
        "voice": "",
        "unnamed_as": "",
        "gender": "",
    }


def test_the_narrations_barkeep_who_speaks_is_the_figure_offered() -> None:
    """The operator, 2026-12-11 ("Failed to make a new character and give them dialog"): the narrator's barkeep spoke in
    its line; the quotation's paragraph offers her, the room she stands in never alone."""
    prose = (
        "The common room is modest but clean, with a stone fireplace crackling in the corner. A handful of patrons, "
        "dockworkers mostly, sit hunched over their drinks. The barkeep looks up as you enter, a weathered woman with "
        'silver-streaked hair and sharp eyes. "Evening. What\'ll it be?"'
    )
    parts = prose_parts(prose)
    at = next(index for index, part in enumerate(parts) if part["quoted"])
    figures = speaking_figures(
        parts, at, [{"name": "Quentin Ashford"}, {"name": "Bram Holloway"}], ["The Copper Kettle"]
    )
    assert figures[0] == {"phrase": "the barkeep", "name": "The Barkeep", "role": "barkeep"}
    assert "the common room" in [one["phrase"] for one in figures]


def test_a_speaker_already_known_is_never_offered_as_someone_new() -> None:
    parts = prose_parts('The Barkeep raises an eyebrow at you. "Water for your friends, is it?"')
    at = next(index for index, part in enumerate(parts) if part["quoted"])
    assert speaking_figures(parts, at, [{"name": "The Barkeep"}]) == []
    assert speaking_figures(parts, at, [{"name": "Marta", "unnamed_as": "a weathered barkeep"}]) == []
    # Unknown, a subject whose second word may be its verb is offered both ways; the decision model picks.
    assert [one["role"] for one in speaking_figures(parts, at, [])] == ["barkeep", "barkeep raises"]


def test_a_quotation_in_another_paragraph_offers_no_one_from_this_one() -> None:
    parts = prose_parts('The old fisherman mends his net.\n\n"Fine weather," someone mutters.')
    at = next(index for index, part in enumerate(parts) if part["quoted"])
    assert speaking_figures(parts, at, []) == []


def test_a_tag_names_who_says_the_quotation() -> None:
    """scen183, 2026-12-11: the narrator's "The thin dice man (to Fennick Quill): ..." and "The barrel-armed landlady
    (to everyone): ..." were saved as its own lines."""
    people = [
        {"id": "mags", "name": "Mags Thornbury", "unnamed_as": "the barrel-armed landlady"},
        {"id": "bran", "name": "Brannoc Two-Fists", "unnamed_as": "a half-orc dockhand"},
    ]
    person, figure = credited_speaker("The barrel-armed landlady (to everyone):", people)
    assert person is not None and person["id"] == "mags" and figure is None
    person, figure = credited_speaker("Brannoc Two-Fists:", people)
    assert person is not None and person["id"] == "bran"
    person, figure = credited_speaker("The thin dice man (to Fennick Quill):", people)
    assert person is None
    assert figure == {"phrase": "the thin dice man", "name": "The Thin Dice Man", "role": "thin dice man"}
    assert credited_speaker("The rain hammers the shutters.", people) == (None, None)
    assert credited_speaker("Then she says:", people) == (None, None)
    # scen190, 2026-12-12: a tag that goes on to what she does is hers, never a new person.
    person, figure = credited_speaker("The barrel-armed landlady pauses, then adds:", people)
    assert person is not None and person["id"] == "mags" and figure is None
    assert credited_speaker("The stranger pauses, then adds:", people) == (None, None)
    assert credited_speaker("Old Hesk:", people) == (
        None,
        {"phrase": "Old Hesk", "name": "Old Hesk", "role": "old hesk"},
    )


def test_an_action_beat_before_a_quotation_tags_its_speaker() -> None:
    # scen185, 2026-12-12: "The half-orc blinks. His fist lowers halfway. "You... what?"" and "The woman in grey leans
    # back. "The Customs House has three doors..."" were saved as the narrator's.
    assert beat_tag(["His fist lowers halfway.", "The half-orc blinks."]) == "The half-orc:"
    assert beat_tag(["The woman in grey leans back."]) == "The woman in grey:"
    brannoc = {"id": "b", "name": "Brannoc Two-Fists", "unnamed_as": "the half-orc dockhand"}
    assert credited_speaker("The half-orc:", [brannoc]) == (brannoc, None)
    # Any other sentence between ends it: the quotation's speaker isn't the beat's.
    assert beat_tag(["Rain hammers the shutters.", "The half-orc blinks."]) is None
    assert beat_tag(["She pauses."]) is None
    assert beat_tag([]) is None


def test_a_voice_in_a_tag_is_its_owners() -> None:
    # scen199, 2026-12-14: "The watchman's voice carries down:" made a new person, "The Watchman's Voice Carries Down",
    # who joined the fight and was killed.
    people = [{"id": "watch", "name": "The Quay Watchman"}, {"id": "mags", "name": "Mags Thornbury"}]
    person, figure = credited_speaker("The watchman's voice carries down:", people)
    assert person is not None and person["id"] == "watch" and figure is None
    person, figure = credited_speaker("Mags Thornbury\u2019s voice (to everyone):", people)
    assert person is not None and person["id"] == "mags"
    # An owner no one is yet is the figure, never the words after the possessive.
    person, figure = credited_speaker("The clerk's voice carries down:", people)
    assert person is None and figure is not None and figure["name"] == "The Clerk"
