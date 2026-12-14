# SPDX-License-Identifier: AGPL-3.0-or-later
"""The server's prompt assembly against the cases the client's suite runs too."""

import json
from typing import Any

import pytest
from zephyrex.extensions.ai_character.Contract import PROMPT_CASES_PATH  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat.Prompt import (  # type: ignore[import-not-found]
    assemble_prompt,
    background_picture_prompt,
    estimate_tokens,
    expand_macros,
    expression_prompt,
    open_hooks_text,
    pick_option,
    portrait_picture_prompt,
    scene_picture_prompt,
    split_reasoning,
    summary_prompt,
    table_gm_prompt,
)

CASES: dict[str, Any] = json.loads(PROMPT_CASES_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES["cases"], ids=[case["name"] for case in CASES["cases"]])
def test_case(case: dict[str, Any]) -> None:
    given = case["input"]
    result = assemble_prompt(
        characters=[CASES["characters"][key] for key in given["characters"]],
        speaker_id=given["speaker_id"],
        persona=given["persona"],
        author_note=given["author_note"],
        history=given["history"],
        context_tokens=given["context_tokens"],
        max_tokens=given["max_tokens"],
        lore=given.get("lore"),
        mode=given.get("mode", "reply"),
        layout=given.get("layout"),
        system_prompt=given.get("system_prompt", ""),
        summary=given.get("summary", ""),
        regex=given.get("regex", []),
        objective=given.get("objective", ""),
        data_bank=given.get("data_bank", ""),
        memories=given.get("memories", ""),
        macros=given.get("macros"),
        template=given.get("template"),
        safety=given.get("safety"),
        table_notes=given.get("table_notes"),
        frame=given.get("frame"),
        scenario=given.get("scenario"),
        group_modes=given.get("group"),
        injections=given.get("injections", []),
    )
    assert result.messages == case["messages"]
    assert result.dropped == case["dropped"]


def test_refuses_a_speaker_not_in_the_chat() -> None:
    with pytest.raises(ValueError, match="The speaker must be one of the chat"):
        assemble_prompt([CASES["characters"]["ada"]], "nobody", None, "", [], 8192, 400)


def test_macros_and_estimate() -> None:
    assert expand_macros("{{char}} greets {{ USER }}. <BOT> waves at <USER>.", {"char": "Ada", "user": "Sam"}) == (
        "Ada greets Sam. Ada waves at Sam."
    )
    assert estimate_tokens({"role": "user", "content": "abcdefgh"}) == 6


@pytest.mark.parametrize("case", CASES["summary_cases"], ids=[case["name"] for case in CASES["summary_cases"]])
def test_summary_case(case: dict[str, Any]) -> None:
    given = case["input"]
    result = summary_prompt(
        [CASES["characters"][key] for key in given["characters"]],
        given["persona"],
        given["history"],
        given["context_tokens"],
        given["max_tokens"],
    )
    assert result.messages == case["messages"]
    assert result.dropped == case["dropped"]


@pytest.mark.parametrize("case", CASES["reasoning_cases"], ids=[case["name"] for case in CASES["reasoning_cases"]])
def test_reasoning_case(case: dict[str, Any]) -> None:
    assert split_reasoning(case["text"]) == (case["reasoning"], case["reply"])


@pytest.mark.parametrize("case", CASES["table_gm_cases"], ids=[case["name"] for case in CASES["table_gm_cases"]])
def test_table_gm_case(case: dict[str, Any]) -> None:
    given = case["input"]
    result = table_gm_prompt(
        [CASES["characters"][key] for key in given["characters"]],
        given["persona"],
        given["history"],
        given["context_tokens"],
        given["max_tokens"],
        given["summary"],
        given["safety"],
        given["table_notes"],
        given.get("frame"),
    )
    assert result.messages == case["messages"]
    assert result.dropped == case["dropped"]


@pytest.mark.parametrize("case", CASES["pick_cases"], ids=[case["name"] for case in CASES["pick_cases"]])
def test_pick_case(case: dict[str, Any]) -> None:
    assert pick_option(case["answer"], case["options"]) == case["picked"]


def test_expression_prompt_case() -> None:
    case = CASES["expression_prompt_case"]
    assert expression_prompt(case["line"], case["options"]) == case["messages"]


@pytest.mark.parametrize("case", CASES["portrait_cases"], ids=[case["name"] for case in CASES["portrait_cases"]])
def test_portrait_case(case: dict[str, Any]) -> None:
    assert portrait_picture_prompt(case["character"], case["asked"]) == case["prompt"]


@pytest.mark.parametrize("case", CASES["background_cases"], ids=[case["name"] for case in CASES["background_cases"]])
def test_background_case(case: dict[str, Any]) -> None:
    given = case["input"]
    characters = [CASES["characters"][key] for key in given["characters"]]
    prompt = background_picture_prompt(characters, given["persona"], given["history"], case["scenario"], case["asked"])
    assert prompt == case["prompt"]


@pytest.mark.parametrize("case", CASES["picture_cases"], ids=[case["name"] for case in CASES["picture_cases"]])
def test_picture_case(case: dict[str, Any]) -> None:
    given = case["input"]
    characters = [CASES["characters"][key] for key in given["characters"]]
    assert scene_picture_prompt(characters, given["persona"], given["history"], given["asked"]) == case["prompt"]


def test_a_turn_after_the_speakers_own_line_is_nudged_in_a_group() -> None:
    # run104's brakka-narrative (chat 5b02e049): a narration asked right after the narrator's own line ended on it, and
    # the story model wrote "Unknown." some 12,700 times. SillyTavern's group nudge gives it a turn to answer.
    # Said as a turn of its own, not a closing system message (contract prompt.$closing).
    nudge = {"role": "user", "content": "([Write the next reply only as Narrator.])"}
    asked = {"role": "user", "channel": "ic", "speaker_character_id": None, "content": "Brakka runs for the cellar."}
    told = {
        "role": "narrator",
        "channel": "ic",
        "speaker_character_id": None,
        "content": "The storm doors are unlocked.",
    }

    def narrated(history: list[dict[str, Any]], mode: str = "narrate") -> list[dict[str, str]]:
        messages: list[dict[str, str]] = assemble_prompt(
            characters=[CASES["characters"]["bram"]],
            speaker_id="c-bram",
            persona=None,
            author_note="",
            history=history,
            context_tokens=8192,
            max_tokens=400,
            mode=mode,
        ).messages
        return messages

    assert narrated([asked, told])[-1] == nudge
    # After the person's line there is a turn to answer: none.
    assert not any("[Write the next reply" in message["content"] for message in narrated([told, asked]))
    # A one-to-one reply on the character's own line: none (SillyTavern sends it only in groups).
    own = {"role": "character", "channel": "ic", "speaker_character_id": "c-bram", "content": "Soup's on."}
    assert not any("[Write the next reply" in message["content"] for message in narrated([asked, own], mode="reply"))


def test_the_vtts_bare_hold_is_not_read_by_the_story_model() -> None:
    # scen186's hooded-stranger, 2026-12-12: with holds in its history, Brakka's blow was answered "The watchman holds."
    from zephyrex.extensions.ai_chat.Prompt import _read

    assert not _read({"role": "system", "channel": "roll", "content": "Ysolde's Rivermen holds."})
    assert _read({"role": "system", "channel": "roll", "content": "Brakka Ironmantle attacks Tobin Reddle: hit."})
    assert _read({"role": "narrator", "channel": "ic", "content": "The rope holds."})


def test_the_seats_own_lines_are_named_theirs() -> None:
    # The operator's Missing Merchant, 2026-12-12: "Narrator: Quentin Ashford (to everyone): "Well?"" stalled the story.
    from zephyrex.extensions.ai_chat.Prompt import named_by_id

    cast = [{"id": "c-mira", "name": "Inspector Mira Kettle"}]
    seat = {"id": "p-quentin", "name": "Quentin Ashford"}
    assert named_by_id(cast, seat) == {"c-mira": "Inspector Mira Kettle", "p-quentin": "Quentin Ashford"}
    assert named_by_id(cast, {"name": "Quentin Ashford"}) == {"c-mira": "Inspector Mira Kettle"}
    assert named_by_id(cast, None) == {"c-mira": "Inspector Mira Kettle"}


def test_the_seats_own_check_is_told_up_to_what_it_found() -> None:
    # scen198 fennick, chat 72a62f72: an Investigation that found the wire loop came back with Fennick opening the box
    # (contract prompt.$roll_seat_check). Someone else's roll gets no such clause.
    from zephyrex.extensions.ai_character.Contract import PROMPT

    clause = str(PROMPT["roll_seat_check"]).replace("{{seat_name}}", "Fennick Quill")

    def told(roll: str) -> str:
        result = assemble_prompt(
            characters=[CASES["characters"]["ada"]],
            speaker_id=None,
            persona={"name": "Fennick Quill", "description": ""},
            author_note="",
            history=[
                {"role": "user", "channel": "ic", "speaker_character_id": None, "content": "I go over the lockbox."},
                {"role": "system", "channel": "roll", "speaker_character_id": None, "content": roll},
            ],
            context_tokens=8192,
            max_tokens=400,
            mode="narrate",
        )
        return "\n".join(str(message["content"]) for message in result.messages)

    assert clause in told("[Roll] Fennick Quill: Investigation (easy). Rolled 21 (19 on the die) against 10: succeeds.")
    assert clause not in told("[Roll] Ada attacks the half-orc dockhand (rolled 3): miss.")


def test_a_roll_is_told_as_what_the_world_does() -> None:
    # scen203, 2026-12-14: one failed lock pick told as "You work at it again" (contract prompt.$roll_world).
    from zephyrex.extensions.ai_character.Contract import PROMPT

    clause = str(PROMPT["roll_world"]).replace("{{seat_name}}", "Fennick Quill")

    def told(persona: dict[str, str] | None) -> str:
        result = assemble_prompt(
            characters=[CASES["characters"]["ada"]],
            speaker_id=None,
            persona=persona,
            author_note="",
            history=[
                {"role": "user", "channel": "ic", "speaker_character_id": None, "content": "I pick the lock."},
                {
                    "role": "system",
                    "channel": "roll",
                    "speaker_character_id": None,
                    "content": "[Roll] Fennick Quill: Dexterity (medium). Rolled 4 (2 on the die) against 15: fails.",
                },
            ],
            context_tokens=8192,
            max_tokens=400,
            mode="narrate",
        )
        return "\n".join(str(message["content"]) for message in result.messages)

    assert clause in told({"name": "Fennick Quill", "description": ""})
    assert "never you or" not in told(None)


def test_only_a_roll_on_the_seat_gets_the_seats_clause() -> None:
    # scen199 c17453c8, 405f70b2: after Fennick's own miss or dash the watchman's club landed on him, no roll behind it,
    # while the note spoke of a blow on Fennick (one-shots blow199a-e). Any other roll says no blow answers it.
    from zephyrex.extensions.ai_character.Contract import PROMPT

    seat = str(PROMPT["roll_seat"]).replace("{{seat_name}}", "Fennick Quill")
    unanswered = str(PROMPT["roll_unanswered"])

    def told(roll: str) -> str:
        result = assemble_prompt(
            characters=[CASES["characters"]["ada"]],
            speaker_id=None,
            persona={"name": "Fennick Quill", "description": ""},
            author_note="",
            history=[
                {"role": "user", "channel": "ic", "speaker_character_id": None, "content": "I swing at him."},
                {"role": "system", "channel": "roll", "speaker_character_id": None, "content": roll},
            ],
            context_tokens=8192,
            max_tokens=400,
            mode="narrate",
        )
        return "\n".join(str(message["content"]) for message in result.messages)

    mine = told("[Roll] Fennick Quill attacks The Quay Watchman (rolled 9): miss.")
    assert seat not in mine and unanswered in mine
    on_me = told("[Roll] The Quay Watchman attacks Fennick Quill (rolled 15): hit, 4 damage.")
    assert seat in on_me and unanswered not in on_me
    other = told("[Roll] Ada attacks the half-orc dockhand (rolled 3): miss.")
    assert seat not in other and unanswered in other


def test_the_seats_own_line_is_told_as_done() -> None:
    # The operator's Missing Merchant stab, 2026-12-13, chat f24fd2f9: the seat's "Stabs the partner in the back" was
    # saved as Quentin Ashford's character line, never a user line, so the act clause (contract prompt.$act_told) never
    # reached the narrator and Mira grabbed his wrist. A user line still gets it; another character's line never does.
    from zephyrex.extensions.ai_character.Contract import PROMPT

    clause = str(PROMPT["act_done"]).split("{{name}}")[1].split("{{line}}")[0]

    def told(role: str, speaker: str | None) -> str:
        result = assemble_prompt(
            characters=[CASES["characters"]["ada"]],
            speaker_id=None,
            persona={"id": "p-quentin", "name": "Quentin Ashford", "description": ""},
            author_note="",
            history=[
                {
                    "role": role,
                    "channel": "ic",
                    "speaker_character_id": speaker,
                    "content": "Stabs the partner in the back.",
                }
            ],
            context_tokens=8192,
            max_tokens=400,
            mode="narrate",
        )
        return "\n".join(str(message["content"]) for message in result.messages)

    assert clause in told("character", "p-quentin")
    assert clause in told("user", None)
    assert clause not in told("character", str(CASES["characters"]["ada"]["id"]))


def test_a_roll_stands_only_until_the_seats_own_next_line() -> None:
    # The operator's Missing Merchant, chat f24fd2f9: Mira's Stealth roll on the way in was still "the latest roll this
    # round" 17 lines later, after the seat's stab, because the round began only at a user line and the seat's lines are
    # its character's (contract prompt.$roll_stands).
    from zephyrex.extensions.ai_character.Contract import PROMPT

    clause = str(PROMPT["roll_stands"]).split("{{roll}}")[0]
    rolled = {
        "role": "system",
        "channel": "roll",
        "speaker_character_id": None,
        "content": "[Roll] Ada: Stealth (medium). Rolled 16 (14 on the die) against 15: succeeds.",
    }
    seat = {"role": "character", "channel": "ic", "speaker_character_id": "p-quentin", "content": "Looks at Ada."}
    after = {"role": "narrator", "channel": "ic", "speaker_character_id": None, "content": "The room is quiet."}

    def told(history: list[dict[str, Any]]) -> str:
        result = assemble_prompt(
            characters=[CASES["characters"]["ada"]],
            speaker_id=str(CASES["characters"]["ada"]["id"]),
            persona={"id": "p-quentin", "name": "Quentin Ashford", "description": ""},
            author_note="",
            history=history,
            context_tokens=8192,
            max_tokens=400,
            mode="reply",
        )
        return "\n".join(str(message["content"]) for message in result.messages)

    assert clause in told([rolled, after])
    assert clause not in told([rolled, seat, after])


def test_the_open_hooks_are_told_to_the_gm_whole() -> None:
    # scen201's Tavern Start, 2026-12-14: the narrator invented a job for the grey-hooded woman.
    told = open_hooks_text({"hooks": [{"name": "The Stranger's Lockbox", "description": "Her father's will."}]})
    assert told.endswith("\n- The Stranger's Lockbox: Her father's will.")
    assert open_hooks_text({"hooks": []}) == ""
    assert open_hooks_text(None) == ""
