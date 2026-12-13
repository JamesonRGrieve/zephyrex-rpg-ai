# SPDX-License-Identifier: AGPL-3.0-or-later
"""Structured lines, against the case file the lite twin runs too."""

from __future__ import annotations

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.PlayerLines import (  # type: ignore[import-not-found]
    banners_as_prose,
    drop_stale_location,
    format_player_lines,
    line_speaker,
    location_line,
    parse_player_lines,
    strip_markup,
)

CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "player-lines-cases.json").read_text())


@pytest.mark.parametrize("case", CASES["parse_cases"], ids=[case["name"] for case in CASES["parse_cases"]])
def test_parsing_lines(case: dict[str, Any]) -> None:
    assert parse_player_lines(case["text"], CASES["people"]) == case["items"]


def test_a_heading_in_how_the_party_sees_someone_unnamed_is_theirs() -> None:
    alias = CASES["alias_parse_case"]
    assert parse_player_lines(alias["text"], alias["people"]) == alias["items"]


def test_formatting_what_it_parses() -> None:
    assert format_player_lines(CASES["format_case"]["items"], CASES["people"]) == CASES["format_case"]["text"]
    owned = CASES["possessive_format_case"]
    assert format_player_lines(owned["items"], CASES["people"]) == owned["text"]
    assert parse_player_lines(owned["text"], CASES["people"]) == owned["items"]
    targets = CASES["target_format_case"]
    assert format_player_lines(targets["items"], CASES["people"]) == targets["text"]
    # A say text that carries its own quotes is stored with exactly one pair (chat d219ba90 05:33).
    quoted = CASES["quoted_format_case"]
    assert format_player_lines(quoted["items"], quoted["people"]) == quoted["text"]


@pytest.mark.parametrize("case", CASES["speaker_cases"], ids=[case["line"] for case in CASES["speaker_cases"]])
def test_a_lines_speaker(case: dict[str, Any]) -> None:
    assert line_speaker(case["line"], CASES["people"]) == case["speaker"]


@pytest.mark.parametrize("case", CASES["markup_cases"], ids=[case["name"] for case in CASES["markup_cases"]])
def test_markup_stripped(case: dict[str, Any]) -> None:
    assert strip_markup(case["text"]) == case["plain"]


LOCATIONS = CASES["location_cases"]


@pytest.mark.parametrize("case", LOCATIONS["cases"], ids=[case["name"] for case in LOCATIONS["cases"]])
def test_a_location_banner(case: dict[str, Any]) -> None:
    assert location_line(case["text"], LOCATIONS["locations"]) == case["line"]


@pytest.mark.parametrize(
    "case", CASES["stale_location_cases"], ids=[case["name"] for case in CASES["stale_location_cases"]]
)
def test_a_stale_location_line_goes_at_save(case: dict[str, Any]) -> None:
    assert drop_stale_location(case["text"], case["current"]) == case["kept"]


def test_a_reply_keeps_no_location_banner() -> None:
    # The operator, 2026-11-24: "It also threw a random location banner in?" The banner is the server's, on a
    # scene change only.
    from zephyrex.extensions.ai_chat.PlayerLines import without_banners

    assert without_banners("[location: Saltmere Quay]\nRain on the quay.") == "Rain on the quay."
    assert without_banners("Rain.\n[Location: Saltmere | the docks]\nMore rain.") == "Rain.\nMore rain."
    assert without_banners("She says [location] twice.") == "She says [location] twice."


def test_a_reply_keeps_no_code_fence() -> None:
    # The operator's test-play, 2026-11-24: a message of nothing but ``` was saved as a line.
    from zephyrex.extensions.ai_chat.PlayerLines import story_reply

    assert story_reply("```") == ""
    assert story_reply("```json\nRain.\n```") == "Rain."
    # The Tavern Start matrix on dev (2026-12-03): a narration saved opening "# Narrator".
    assert story_reply("# Narrator\nYou are behind the dice table now.") == "You are behind the dice table now."
    assert story_reply("## GM:\nRain.") == "Rain."
    # A scene title too (build96's Tavern Start: "# The Leaning Lantern The tavern erupts." saved into the prose).
    assert story_reply("# The Leaning Lantern\nRain.") == "Rain."
    # The narrator's own label (build96's Tavern Start: "Narrator: Mags vaults the bar with her cudgel.").
    assert story_reply('Narrator: Mags vaults the bar.\nNarrator: Mags: "Not in my house!"') == (
        'Mags vaults the bar.\nMags: "Not in my house!"'
    )
    assert story_reply("[location: Quay]\nShe says `hush`.") == "She says `hush`."
    # The opening's company line, copied by the narrator (build96's Tavern Start).
    assert story_reply("The rain has stopped.\n\nWith you: Fennick Quill, Corin Ashvale.") == "The rain has stopped."


def test_a_line_keeps_no_roleplay_asterisks() -> None:
    # chaos-corin on dev, 2026-12-04, 17:39Z: lines saved wrapped in asterisks, and with a lone one at the end.
    from zephyrex.extensions.ai_chat.PlayerLines import story_reply

    wrapped = "*Ysolde Varrin hasn't moved. Her knife is out now…*"
    assert story_reply(wrapped) == "Ysolde Varrin hasn't moved. Her knife is out now…"
    trailing = "Saffi Lark flinches on the cellar stairs, her bow ribbons trembling.*"
    assert story_reply(trailing) == "Saffi Lark flinches on the cellar stairs, her bow ribbons trembling."
    assert story_reply("*The door creaks.\nRain falls.*") == "The door creaks.\nRain falls."
    # Emphasis inside a line, and bold, stay.
    kept = "*grins* Fine.\nShe is *very* sure.\n**Run!**"
    assert story_reply(kept) == kept
    assert story_reply("*grins* Fine.*") == "*grins* Fine."


def test_a_role_label_over_its_own_line_is_dropped() -> None:
    # Chat 44a36f84 on dev (build97, 05:46Z): "The barrel-armed landlady. The barrel-armed landlady stands at the top of
    # the cellar stairs" saved, a role label over her own sentence joined into the narration.
    from zephyrex.extensions.ai_chat.PlayerLines import story_reply

    told = "The barrel-armed landlady stands at the top of the cellar stairs, cudgel in hand."
    for label in ("The barrel-armed landlady:", "The barrel-armed landlady.", "**The barrel-armed landlady.**"):
        assert story_reply(f"Barrels roll on the stone floor.\n{label}\n{told}") == (
            f"Barrels roll on the stone floor.\n{told}"
        )
    assert story_reply("**Mags**\n\nMags's cudgel comes down.") == "Mags's cudgel comes down."
    # A sentence of its own, and a label over someone else's line, stay.
    kept = "Rain falls.\nRain falls harder.\nHe sighed.\nHe sighed again.\nMags:\nCorin ducks."
    assert story_reply(kept) == kept


def test_a_role_label_inline_before_its_own_sentence_is_dropped() -> None:
    # scen184, 2026-12-12: "The watchman. The watchman, is making his rounds along the quay." in every narration.
    from zephyrex.extensions.ai_chat.PlayerLines import story_reply

    told = "The watchman. The watchman, is making his rounds along the quay. He doesn't look up."
    assert story_reply(told) == "The watchman is making his rounds along the quay. He doesn't look up."
    after = "Rain hammers the shutters. The woman in grey. The woman in grey, pushes a coin purse across the table."
    assert story_reply(after) == "Rain hammers the shutters. The woman in grey pushes a coin purse across the table."
    assert story_reply("Mags Thornbury. Mags Thornbury's cudgel comes down.") == "Mags Thornbury's cudgel comes down."
    mates = "The half-orc's two mates. The half-orc's two mates, have been watching from the bar."
    assert story_reply(mates) == "The half-orc's two mates have been watching from the bar."
    # A sentence said again stays.
    kept = "Rain falls. Rain falls harder. He sighed. He sighed again."
    assert story_reply(kept) == kept


def test_a_bare_speech_header_is_dropped() -> None:
    # run98's Tavern Start, brakka-narrative: empty "Name (to whom):" lines saved as speech bubbles before the line.
    from zephyrex.extensions.ai_chat.PlayerLines import story_reply

    told = 'Corin Ashvale (to Brakka):\nCorin Ashvale (to everyone):\nCorin Ashvale (to everyone): "This is madness."'
    assert story_reply(told) == 'Corin Ashvale (to everyone): "This is madness."'
    # Speech with words, an action and a time stay.
    kept = 'Mags (to everyone): "Out!"\nMags slams the bar.\nAt dawn: the bell rings.'
    assert story_reply(kept) == kept


# Run100's Tavern Start, brannoc: Ysolde's Rivermen said a model's note aloud.
def test_a_models_out_of_character_note_never_enters_the_story() -> None:
    from zephyrex.extensions.ai_chat.PlayerLines import story_reply

    reply = (
        "Ysolde's Rivermen (to everyone): \"_Mechanical note: Brannoc is not a PC in this story; Ysolde is speaking to"
        ' Brannoc Two-Fists, who is NPC-tagged."\n'
        "(OOC: the rivermen hold the quay)\n"
        "Ysolde's Rivermen (to Ysolde Varrin): \"Aye, Mistress. We'll watch the quay.\""
    )
    assert story_reply(reply) == "Ysolde's Rivermen (to Ysolde Varrin): \"Aye, Mistress. We'll watch the quay.\""
    # A story's own notes are kept.
    kept = 'Brakka Ironmantle (to Fennick Quill): "Note this: we leave at dawn."\nThe note: unsigned, smelling of tar.'
    assert story_reply(kept) == kept


def test_a_reply_line_in_an_assistants_voice_never_enters_the_story() -> None:
    # Run100's pell (chat 8a8a8ef6): saved as the narrator's line between two combat turns.
    from zephyrex.extensions.ai_chat.PlayerLines import story_reply

    reply = (
        "The riverman's cudgel cracks against the constable's shoulder.\n"
        "I'll continue with the next turn. Let me know what you'd like to do!\n"
        "Let me know if you want the rivermen to flee.\n"
        "Narrator: I'll describe the cellar next."
    )
    assert story_reply(reply) == "The riverman's cudgel cracks against the constable's shoulder."
    # Run104's chaos (chat 927c5de3): a reply that asked instead of telling.
    asked = (
        "I need to clarify before proceeding: the paunchy constable has not yet arrived.\n"
        "Fennick Quill is hidden behind the bar.\n"
        "Would you like to: continue the scene, or have the constable arrive now?\n"
        "I'll wait for your action before continuing the scene."
    )
    assert story_reply(asked) == "Fennick Quill is hidden behind the bar."
    # Speech under a name is the speaker's own, whatever its words.
    spoken = "Brakka Ironmantle: \"I'll continue on my own, then.\"\nMags Thornbury: Let me know when you're paid up."
    assert story_reply(spoken) == spoken


def test_italics_around_a_tag_or_a_sentence_come_off() -> None:
    from zephyrex.extensions.ai_chat.PlayerLines import story_reply

    # scen186's party-introductions, 2026-12-12: the italic tag was no tag, and her name was saved as her action.
    told = (
        '_Brakka Ironmantle (to Fennick Quill):_ "Brakka Ironmantle." _She glances at the half-orc dockhand._'
        ' "And I\'m not."'
    )
    assert story_reply(told) == (
        'Brakka Ironmantle (to Fennick Quill): "Brakka Ironmantle." She glances at the half-orc dockhand.'
        ' "And I\'m not."'
    )
    assert story_reply("She will _never_ pay.") == "She will _never_ pay."


def test_a_do_that_opens_with_a_pronoun_is_joined_to_the_name() -> None:
    # The operator's Missing Merchant, 2026-12-11: "The Barkeep She keeps her grip on A stranger's wrist".
    case = CASES["pronoun_format_case"]
    assert format_player_lines(case["items"], CASES["people"]) == case["text"]


def test_a_speaker_heading_run_on_starts_its_own_line() -> None:
    # scen188's arrival-duck, 2026-12-12: two headings on one line, saved as narration.
    from zephyrex.extensions.ai_chat.PlayerLines import heads_on_own_lines

    run_on = (
        'The half-orc dockhand (to Fennick Quill): "You saying he\'s the cheat?" The half-orc dockhand (to Tobin'
        ' Reddle): "Or you saying you ain\'t?"'
    )
    assert heads_on_own_lines(run_on) == (
        'The half-orc dockhand (to Fennick Quill): "You saying he\'s the cheat?"\nThe half-orc dockhand (to Tobin'
        ' Reddle): "Or you saying you ain\'t?"'
    )
    prose = "Rain falls. The fire (to warm us) crackles."
    assert heads_on_own_lines(prose) == prose
    assert heads_on_own_lines('Mags (to everyone): "Out." She points at the door.') == (
        'Mags (to everyone): "Out." She points at the door.'
    )


def test_a_line_asking_for_a_roll_never_enters_the_story() -> None:
    # scen188, 2026-12-12: "I need to roll for this attack." saved as the narrator's line after the VTT had rolled it.
    from zephyrex.extensions.ai_chat.PlayerLines import without_meta_notes

    assert without_meta_notes("The blade bites deep.\nI need to roll for this attack.") == "The blade bites deep."


def test_a_reply_line_in_an_assistants_voice_is_kept_and_found() -> None:
    # The operator, 2026-12-13: nothing a model writes is dropped on its own. Run100's pell (chat 8a8a8ef6): the lines
    # in an assistant's voice stay in the saved reply, found for its flag (stepped_out), and out of what the story
    # model reads (Prompt.py's _story_only).
    from zephyrex.extensions.ai_chat.PlayerLines import meta_lines, story_form

    reply = (
        "The riverman's cudgel cracks against the constable's shoulder.\n"
        "I'll continue with the next turn. Let me know what you'd like to do!\n"
        "Narrator: The rain keeps on."
    )
    assert story_form(reply) == (
        "The riverman's cudgel cracks against the constable's shoulder.\n"
        "I'll continue with the next turn. Let me know what you'd like to do!\n"
        "The rain keeps on."
    )
    assert meta_lines(story_form(reply)) == ["I'll continue with the next turn. Let me know what you'd like to do!"]


def test_a_banner_reads_as_its_place() -> None:
    # scen198: "Narrator: [location: Harrowgate Customs House | Harrowgate]" closed a voice's turn as raw markup.
    told = "[location: Harrowgate Customs House | Harrowgate]\nThe rain hammers the quay."
    assert banners_as_prose(told) == "Harrowgate Customs House, Harrowgate.\nThe rain hammers the quay."
    assert banners_as_prose("No banner [location: here] inside a line.") == "No banner [location: here] inside a line."
