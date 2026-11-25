# SPDX-License-Identifier: AGPL-3.0-or-later
"""A voice per character and one for the narrator (the operator, 2026-11-25: "Voices per character plus a narrator.
Actions read by narrator, quotes by character voice")."""

from __future__ import annotations

from zephyrex.extensions.ai_chat.Speech import cast_voice, narrator_voice, read_voices  # type: ignore[import-not-found]

KOKORO = read_voices(
    {
        "voices": [
            {"id": "af_heart", "language": "en-us", "gender": "female"},
            {"id": "bf_emma", "language": "en-gb", "gender": "female"},
            {"id": "am_adam", "language": "en-us", "gender": "male"},
            {"id": "bm_george", "language": "en-gb", "gender": "male"},
            {"id": "bm_lewis", "language": "en-gb", "gender": "male"},
            {"id": "ff_siwis", "language": "fr-fr", "gender": "female"},
        ]
    }
)


def test_a_person_keeps_one_voice_of_their_gender_never_the_narrators() -> None:
    seraphine = cast_voice(KOKORO, "03360ac6", "female")
    assert seraphine in ("af_heart", "bf_emma") and cast_voice(KOKORO, "03360ac6", "female") == seraphine
    garrow = cast_voice(KOKORO, "194e496d", "male")
    assert garrow in ("am_adam", "bm_lewis")


def test_a_person_with_no_gender_gets_any_english_voice_but_the_narrators() -> None:
    for who in ("a", "b", "c", "d", "e", "f"):
        assert cast_voice(KOKORO, who, None) in ("af_heart", "bf_emma", "am_adam", "bm_lewis")


def test_the_narrator_is_bm_george_when_the_model_has_it_and_the_models_own_default_otherwise() -> None:
    assert narrator_voice(KOKORO) == "bm_george"
    assert narrator_voice(read_voices({"voices": [{"id": "alloy"}]})) is None
    assert narrator_voice([]) is None
    assert cast_voice([], "x", "female") is None
