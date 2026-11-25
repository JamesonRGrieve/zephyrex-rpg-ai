# SPDX-License-Identifier: AGPL-3.0-or-later
"""A spoken turn sorted into the composer's items (the operator, 2026-11-25: "A voice input needs to be parsed and then
fed to the classification model to rewrite into actions, speech and GM")."""

from __future__ import annotations

import json

from zephyrex.extensions.ai_chat.VoiceTurn import (  # type: ignore[import-not-found]
    voice_faithful,
    voice_turn_items,
    voice_turn_request,
)

NAMES = ["Seraphine Dusk", "Garrow Blackthorn", "Hester Crane"]
SPOKEN = "I kneel by the fire and tell Hester we found her diary. Can I roll insight on her?"


def test_the_request_names_the_seat_and_whom_they_may_address() -> None:
    body = voice_turn_request("reformat", SPOKEN, "Seraphine Dusk", NAMES)
    system = body["messages"][0]["content"]
    assert "playing Seraphine Dusk" in system and "Hester Crane" in system
    item = body["response_format"]["json_schema"]["schema"]["properties"]["items"]["items"]["properties"]
    assert item["kind"]["enum"] == ["say", "do", "ooc"] and "speaker" not in item


def test_the_gm_s_turn_also_narrates_and_names_each_speaker() -> None:
    item = voice_turn_request("reformat", "The fire gutters.", None, NAMES)["response_format"]["json_schema"]["schema"][
        "properties"
    ]["items"]["items"]["properties"]
    assert "narrate" in item["kind"]["enum"] and "speaker" in item


def test_the_answer_is_read_and_held_to_the_names_offered() -> None:
    answer = {
        "items": [
            {"kind": "do", "target": None, "text": "kneels by the fire"},
            {"kind": "say", "target": "Hester Crane", "text": "We found her diary."},
            {"kind": "ooc", "target": "Someone Else", "text": "Can I roll insight on her?"},
            {"kind": "narrate", "target": None, "text": "not the seat's"},
        ]
    }
    items = voice_turn_items(json.dumps(answer), NAMES, gm=False)
    assert [(one["kind"], one["target"]) for one in items or []] == [("do", None), ("say", "Hester Crane"), ("ooc", None)]
    assert voice_turn_items("not json", NAMES, gm=False) is None


def test_the_player_s_words_are_kept_and_a_rewrite_is_refused() -> None:
    kept = [
        {"text": "kneels by the fire"},
        {"text": "Hester, we found her diary."},
        {"text": "Can I roll insight on her?"},
    ]
    assert voice_faithful(SPOKEN, kept)
    rewritten = [{"text": "drops to one knee beside the hearth"}, {"text": "We have recovered the lady's journal."}]
    assert not voice_faithful(SPOKEN, rewritten)
