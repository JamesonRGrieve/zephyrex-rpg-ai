# SPDX-License-Identifier: AGPL-3.0-or-later
"""The narrator's interludes and the free-text check, against the case file the lite twin runs too."""

from __future__ import annotations

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Prompt import forbid_text  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.VoiceGuard import (  # type: ignore[import-not-found]
    complete_text,
    meta_break,
    narrate_segments,
    paragraph_cut,
    plain_dashes,
    replay_of,
    seat_cut,
    speaks_for,
    stranger_in,
)

CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "voice-guard-cases.json").read_text())


@pytest.mark.parametrize("case", CASES["segment_cases"], ids=[case["name"] for case in CASES["segment_cases"]])
def test_a_narrations_segments(case: dict[str, Any]) -> None:
    assert narrate_segments(case["text"], case["cast"], case["seat"]) == case["segments"]


@pytest.mark.parametrize("case", CASES["speaks_cases"], ids=[case["name"] for case in CASES["speaks_cases"]])
def test_speaking_for_the_seat(case: dict[str, Any]) -> None:
    assert speaks_for(case["text"], case["refs"]) == case["hit"]


@pytest.mark.parametrize("case", CASES["stranger_cases"], ids=[case["name"] for case in CASES["stranger_cases"]])
def test_a_stranger_in_the_party(case: dict[str, Any]) -> None:
    assert stranger_in(case["text"]) == case["hit"]


@pytest.mark.parametrize("case", CASES["complete_cases"], ids=[case["name"] for case in CASES["complete_cases"]])
def test_a_complete_reply(case: dict[str, Any]) -> None:
    assert complete_text(case["text"]) == case["complete"]


@pytest.mark.parametrize("case", CASES["meta_cases"], ids=[case["name"] for case in CASES["meta_cases"]])
def test_breaking_character(case: dict[str, Any]) -> None:
    assert meta_break(case["text"]) == case["hit"]


@pytest.mark.parametrize("case", CASES["dash_cases"], ids=[case["name"] for case in CASES["dash_cases"]])
def test_no_em_dashes(case: dict[str, Any]) -> None:
    assert plain_dashes(case["text"]) == case["plain"]


@pytest.mark.parametrize("case", CASES["seat_cut_cases"], ids=[case["name"] for case in CASES["seat_cut_cases"]])
def test_acting_for_the_seat_is_cut(case: dict[str, Any]) -> None:
    assert seat_cut(case["text"], case["seat"]) == case["cut"]


@pytest.mark.parametrize("case", CASES["replay_cases"], ids=[case["name"] for case in CASES["replay_cases"]])
def test_a_replay(case: dict[str, Any]) -> None:
    assert replay_of(case["text"], case["earlier"], case.get("told", [])) == case["hit"]


@pytest.mark.parametrize("case", CASES["forbid_cases"], ids=[case["name"] for case in CASES["forbid_cases"]])
def test_a_replays_spans_are_forbidden_together(case: dict[str, Any]) -> None:
    assert forbid_text(case["forbid"]) == case["text"]


@pytest.mark.parametrize("case", CASES["runaway_cases"], ids=[case["name"] for case in CASES["runaway_cases"]])
def test_a_runaway_stops_at_a_paragraph(case: dict[str, Any]) -> None:
    assert paragraph_cut(case["text"]) == case["cut"]


def test_a_beat_that_repeats_a_prompt_instruction_is_no_story() -> None:
    # run105e's the-tavern-start-corin, 2026-12-08: roll_told saved word for word as the narration.
    from zephyrex.extensions.ai_chat.VoiceGuard import instruction_echo

    leaked = (
        "The table just rolled: «Corin Ashvale's attempt matches nothing the VTT can resolve in this fight: no blow"
        " is struck.». Open your narration by showing that outcome as it fell, in the story's own words: the roll"
        " line is already on the page, so never copy it. A hit lands and wounds by its damage, a miss misses, a"
        " failed check fails and a held turn is a pause. Never change, soften, skip or re-roll it, and tell no other"
        " blow than that one."
    )
    assert instruction_echo(leaked)
    assert not instruction_echo("The fire bolt sizzles past his shoulder and splashes against the wall beside him.")
    assert not instruction_echo("")


def test_a_line_that_only_repeats_the_group_nudge_is_dropped() -> None:
    # The operator's Missing Merchant, 2026-12-11: "[Write the next reply only as Narrator.]" saved as the narration.
    from zephyrex.extensions.ai_chat.VoiceGuard import without_instruction_lines

    told = "The barkeep snorts.\n[Write the next reply only as Narrator.]\nRain drums on the shutters."
    assert without_instruction_lines(told) == "The barkeep snorts.\nRain drums on the shutters."
    assert without_instruction_lines("Write it down, she says, and reply only as you must.") != ""


@pytest.mark.parametrize(
    "line",
    [
        "Quentin Ashford: Deception (medium). Rolled 12 (10 on the die) against 15: fails.",
        "Mira Kettle: Intelligence (medium).",
        "Rolled 15 (13 on the die) against 15: succeeds.",
        "Quentin Ashford tries to pass it off as a joke: Deception (medium), DC 15. Success (15 or more): She laughs."
        " Failure: She calls the watch. A natural 1: She throws him out. A natural 20: She stands him a drink.",
        "Bram: Athletics (hard), with advantage. Rolled 22 (20 on the die) against 20: succeeds, a natural 20.",
        "The Quay Watchman holds. Fennick Quill has not acted yet this round.",
        "Fennick Quill has not acted yet this round.",
        "[Roll] Mags Thornbury tries to coax the engine back to life: Persuasion (medium), DC 15. Success (15 or more):"
        " It roars. Failure: It does not. A natural 1: A backfire. A natural 20: It purrs.",
        # scen198: the stakes split into Mags Thornbury's quoted lines, and their tail as narration.
        'Mags Thornbury (to everyone): "[Roll] Fennick Quill tries to scramble away: Athletics (medium), DC 15."',
        'Mags Thornbury (to everyone): "Success (15 or more): Fennick Quill slips away."',
        'Mags Thornbury (to everyone): "Failure: The watchman is too quick."',
        "A natural 1: Fennick Quill trips into a puddle. A natural 20: Fennick Quill vanishes like smoke.",
        # scen203: a shove's stakes, used on someone, never cast.
        "Fennick Quill uses Shove (knock prone) on the half-orc's two mates. To save: DC 11 Strength saving throw."
        " Failed save: The target has the Prone condition. Saved: Nothing happens.",
    ],
)
def test_a_beat_that_only_repeats_a_roll_line_is_a_roll_echo(line: str) -> None:
    # The operator's Missing Merchant, 2026-12-11: roll lines saved as narration and as a character's line.
    from zephyrex.extensions.ai_chat.VoiceGuard import roll_echo

    assert roll_echo(line)


def test_the_roll_mark_is_taken_off_a_line_of_the_story() -> None:
    # scen195, 2026-12-13: "[Roll] The half-orc dockhand (to Sister Maelis Varn): ..." saved as his line.
    from zephyrex.extensions.ai_chat.VoiceGuard import unmarked, without_instruction_lines

    said = '[Roll] The half-orc dockhand (to Sister Maelis Varn): "Forgiveness, sister."'
    assert unmarked(said) == 'The half-orc dockhand (to Sister Maelis Varn): "Forgiveness, sister."'
    assert without_instruction_lines(f"Rain falls.\n{said}") == f"Rain falls.\n{unmarked(said)}"
    assert unmarked("She said [Roll] twice.") == "She said [Roll] twice."


def test_story_that_mentions_a_roll_is_not_a_roll_echo() -> None:
    from zephyrex.extensions.ai_chat.VoiceGuard import roll_echo

    assert not roll_echo("The dice rattle across the table and the barkeep laughs.")
    assert not roll_echo('Mira Kettle: "We rolled into town at dawn."')
    assert not roll_echo("Bram Holloway: Fine.")
    assert not roll_echo("The line holds.")
    assert not roll_echo('Delia Marsh (to everyone): "Failure is not an option, Mags."')
    assert not roll_echo('Mags Thornbury (to everyone): "You\'re barred."')


def test_a_cast_description_behind_a_name_label_is_a_replay() -> None:
    # scen188, 2026-12-12: the wet-cloaked rivermen's cast description, stat block and all, saved as the narration.
    from zephyrex.extensions.ai_chat.VoiceGuard import replay_of

    told = [
        "Three of Ysolde's smugglers, wet-cloaked and carrying cudgels, who wait in the alley. Stat block: SRD Bandit."
    ]
    leaked = (
        "The wet-cloaked rivermen: Three of Ysolde's smugglers, wet-cloaked and carrying cudgels, who wait in the"
        " alley. Stat block: SRD Bandit."
    )
    assert replay_of(leaked, [], told) is not None
    assert replay_of("The rivermen step out of the alley, cudgels raised.", [], told) is None


def test_a_voice_reply_ends_where_it_speaks_or_acts_as_the_seat() -> None:
    # scen191, 2026-12-12: the watchman's and Maelis's turns came back as Fennick's lines and were saved as theirs.
    from zephyrex.extensions.ai_chat.VoiceGuard import voice_seat_cut

    reply = (
        "The Quay Watchman's boots ring on the wet stone.\n"
        'Fennick Quill (to everyone): "I can pick the office lock."\n'
        "The watchman moves on."
    )
    assert voice_seat_cut(reply, "Fennick Quill") == "The Quay Watchman's boots ring on the wet stone."
    assert voice_seat_cut("Fennick Quill retrieves his lockpicks.", "Fennick Quill") == ""
    kept = 'Mags (to Fennick Quill): "Fennick Quill, look at this."\nFennick Quill\'s coat drips.'
    assert voice_seat_cut(kept, "Fennick Quill") == kept
    assert voice_seat_cut(reply, "") == reply
    told = 'Magistrate Corwin Aldous (to everyone): "Fennick Quill works the picks with practiced precision."'
    assert voice_seat_cut(told, "Fennick Quill") == ""


def test_a_roll_line_echoed_with_its_mark_is_still_an_echo() -> None:
    # scen193, 2026-12-13: roll lines are read back marked "[Roll]" (contract prompt.$roll_mark).
    from zephyrex.extensions.ai_chat.VoiceGuard import roll_echo

    assert roll_echo("[Roll] Ysolde Varrin: Sleight of Hand (medium). Rolled 11 against 15: fails.")
    assert not roll_echo("[Roll] The riverman's eyes narrow.")


def test_the_store_keeps_no_table_words_in_a_story_line() -> None:
    # The operator, 2026-12-13: "[Roll] Inspector Mira Kettle: Persuasion ..." saved as the Barkeep's line.
    from zephyrex.extensions.ai_chat.VoiceGuard import without_table_lines

    roll = "[Roll] Inspector Mira Kettle: Persuasion (medium). Rolled 12 (10 on the die) against 15: fails."
    assert without_table_lines(roll) == ""
    assert without_table_lines(f"The barkeep glares.\n{roll}") == "The barkeep glares."
    assert without_table_lines("[Roll] The barkeep glares.") == "The barkeep glares."
    assert without_table_lines("The dice rattle across the table.") == "The dice rattle across the table."


def test_a_sentence_the_decider_cleared_as_the_declared_action_is_kept() -> None:
    # The operator's Missing Merchant, 2026-12-13: "Sprints through the door" answered with this, flagged as narrating
    # what Quentin chose.
    from zephyrex.extensions.ai_chat.VoiceGuard import seat_cut, seat_hits

    told = "The cold fog hits you like a wall as you spill out into the street. The tavern door swings shut behind you."
    first = "The cold fog hits you like a wall as you spill out into the street."
    assert seat_cut(told, "Quentin Ashford") == ""
    assert seat_hits(told, "Quentin Ashford") == [first]
    assert seat_cut(told, "Quentin Ashford", {first}) == told
    # The seat's speech is never passed, cleared or not.
    spoken = 'Quentin Ashford (to everyone): "Run!"'
    assert seat_hits(spoken, "Quentin Ashford") == []
    assert seat_cut(spoken, "Quentin Ashford", {spoken}) == ""
