# SPDX-License-Identifier: AGPL-3.0-or-later
"""No vox outside 40k (the operator, 2026-11-25: "The decision model prompts are mentioning vox in DnD campaigns")."""

from __future__ import annotations

from zephyrex.extensions.ai_chat.SpeechOptions import (  # type: ignore[import-not-found]
    manner_forms,
    manners_listed,
    prompt_manners,
)
from zephyrex.extensions.ai_chat.TurnDecision import turn_question  # type: ignore[import-not-found]


def test_a_5e_campaign_offers_no_vox() -> None:
    assert prompt_manners("srd-5e") == ["speak", "whisper", "shout"]
    assert manner_forms(prompt_manners("srd-5e")) == ""
    assert manners_listed(prompt_manners("srd-5e")) == "speak, whisper or shout"


def test_an_unknown_system_offers_the_base_alone() -> None:
    assert prompt_manners(None) == ["speak", "whisper", "shout"]


def test_a_40k_campaign_offers_vox() -> None:
    assert prompt_manners("dark-heresy-2e") == ["speak", "whisper", "shout", "vox", "voxcast"]
    assert manner_forms(prompt_manners("dark-heresy-2e")) == "; vox to X; voxcast"
    assert manners_listed(prompt_manners("dark-heresy-2e")) == "speak, whisper, shout, vox or voxcast"


def test_the_decision_question_names_vox_only_when_someone_is_on_it() -> None:
    cast = [{"id": "a", "name": "Seraphine Dusk"}, {"id": "b", "name": "Garrow Blackthorn"}]
    plain, _ = turn_question(cast, [], None, "character", "Thorne", ["a", "b"], False, False)
    assert "vox" not in plain["instructions"]
    on_vox, _ = turn_question(cast, [], None, "character", "Thorne", ["a", "b"], False, True)
    assert "on vox" in on_vox["instructions"]
