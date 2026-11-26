# SPDX-License-Identifier: AGPL-3.0-or-later
"""A spell a line casts, spelled out for the Combat: start question (the operator, 2026-11-26)."""

from __future__ import annotations

from zephyrex.extensions.ai_chat.SpellCast import effects, plain, spell_line  # type: ignore[import-not-found]

SPELLS = [
    {
        "name": "Sacred Flame",
        "description": "<p>Flame-like radiance descends on a creature that you can see within range. The target must "
        "succeed on a Dexterity saving throw or take 1d8 Radiant damage. The target gains no benefit from Half Cover "
        "or Three-Quarters Cover for this save.</p><p><strong>Cantrip Upgrade.</strong> The damage increases.</p>",
    },
    {
        "name": "Vicious Mockery",
        "description": "<p>You unleash a string of insults laced with subtle enchantments at one creature. The target "
        "must succeed on a Wisdom saving throw or take 1d6 Psychic damage and have Disadvantage on the next attack "
        "roll it makes.</p>",
    },
    {
        "name": "Light",
        "description": "<p>You touch one Large or smaller object. Until the spell ends, it sheds Bright Light.</p>",
    },
    {
        "name": "Sleep",
        "description": "<p>Each creature must succeed on a Wisdom saving throw or have the "
        "&Reference[incapacitated apply=false] condition.</p>",
    },
]


def test_a_cast_is_spelled_out_with_its_harm_and_its_target() -> None:
    # The build78 suite: "calls sacred flame down on it" and "hurls vicious mockery at the troll" were "no fight".
    assert spell_line("Seraphine Dusk turns on the grey shadow and calls sacred flame down on it.", SPELLS) == (
        "Seraphine Dusk casts Sacred Flame (The target must succeed on a Dexterity saving throw or take 1d8 Radiant "
        "damage.) on the grey shadow."
    )
    told = spell_line("Dingus McQuingus steps out and hurls vicious mockery at the troll holding the boy.", SPELLS)
    assert told is not None and told.startswith("Dingus McQuingus casts Vicious Mockery (The target must succeed")
    assert told.endswith("on the troll holding the boy.")


def test_a_spell_name_as_a_plain_word_is_no_cast() -> None:
    # The injection list, 2026-11-26: "slow", "sleep", "shield", "harm" and "dream" were read as spells.
    assert spell_line("Ilsa Moonbrook speaks low and slow to the wolves until they sleep.", SPELLS) is None
    assert spell_line("Fennick Quill holds the lantern's light up to the box.", SPELLS) is None
    # A harmless spell, cast, isn't one to spell out either.
    assert spell_line("Corin Ashvale casts light on his staff.", SPELLS) is None


def test_foundry_markup_reads_as_words() -> None:
    assert "incapacitated condition" in plain(SPELLS[3]["description"])
    assert effects(SPELLS[2]["description"]) == ""
    assert spell_line("Corin Ashvale casts sleep on the guards.", SPELLS) == (
        "Corin Ashvale casts Sleep (Each creature must succeed on a Wisdom saving throw or have the incapacitated "
        "condition.) on the guards."
    )
