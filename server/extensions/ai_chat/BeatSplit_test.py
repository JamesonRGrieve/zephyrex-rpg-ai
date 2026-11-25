# SPDX-License-Identifier: AGPL-3.0-or-later
"""Speech with an action inside it is split, never stored with a second pair of quotes (the operator, 2026-11-25:
"Garrows line is mangled", chat 921f190d f846853b)."""

from __future__ import annotations

from zephyrex.extensions.ai_chat.PlayerLines import format_player_lines  # type: ignore[import-not-found]

GARROW = [{"id": "g", "name": "Garrow Blackthorn"}]


def test_garrows_line_is_speech_his_action_and_speech() -> None:
    said = (
        '"We\'re here because Lord Ashgrove paid us well. And because..." He glances back at the portrait. '
        '", things that die badly often come back badly."'
    )
    item = {"kind": "say", "speaker_id": "g", "target_id": None, "manner": "speak", "text": said}
    assert format_player_lines([item], GARROW).split("\n") == [
        'Garrow Blackthorn (to everyone): "We\'re here because Lord Ashgrove paid us well. And because..."',
        "Garrow Blackthorn glances back at the portrait.",
        'Garrow Blackthorn (to everyone): "Things that die badly often come back badly."',
    ]


def test_plain_speech_keeps_one_pair_of_quotes() -> None:
    item = {"kind": "say", "speaker_id": "g", "target_id": None, "manner": "speak", "text": '"Stay close."'}
    assert format_player_lines([item], GARROW) == 'Garrow Blackthorn (to everyone): "Stay close."'


def test_an_action_not_told_by_a_pronoun_is_the_narrators() -> None:
    item = {
        "kind": "say",
        "speaker_id": "g",
        "target_id": None,
        "manner": "speak",
        "text": '"Listen." The candles gutter. "Something moved."',
    }
    assert format_player_lines([item], GARROW).split("\n") == [
        'Garrow Blackthorn (to everyone): "Listen."',
        "Narrator: The candles gutter.",
        'Garrow Blackthorn (to everyone): "Something moved."',
    ]
