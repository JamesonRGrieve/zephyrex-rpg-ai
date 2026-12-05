# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dice a model wrote itself (Zephyrex RPG's live test, 2026-11-23: "Tam Quickfoot rolls Initiative:
[roll=1d20+6]"). Mechanics are never a model's (rpg-ai's rule): rolls, legal actions and outcomes come
from the VTT. invented_rolls finds the spans; the stream says mechanics_problem and the client asks again
with forbid {reason: "mechanics", note}. The twin of client/src/lib/mechanics.ts, held to
contract/mechanics-cases.json.
"""

from __future__ import annotations

import re

_PATTERNS = (
    # A roll macro: [roll=1d20+6], [roll: 2d6].
    re.compile(r"\[roll\s*[=:][^\]]*\]", re.IGNORECASE),
    # "Tam Quickfoot rolls Initiative:": someone rolling a named test, then a result.
    re.compile(r"\b[A-Z][\w'\u2019-]*(?: [A-Z][\w'\u2019-]*){0,3} rolls? (?:for )?[A-Z][\w ]{0,30}:"),
    # Dice notation outside a macro: 1d20, 2d6+3.
    re.compile(r"(?<![\w=\[])\d+d\d+(?:\s*[+-]\s*\d+)?\b"),
    # A rolled number: "rolls a 17", "rolled an 8".
    re.compile(r"\brol(?:ls|led) an? \d+\b", re.IGNORECASE),
    # A roll announced: "I'll roll for both characters - …" (live run 4, chat aa050327).
    re.compile(r"\b(?:I'll|I will|let me) roll\b[^.!?]*", re.IGNORECASE),
    # A labelled roll's result, and a roll against a target number (build89's suite, The Red Hand Bandits: "Attack
    # roll: 10 (8 + 2) vs AC 15 → MISS" in the narration, for a javelin the VTT never rolled).
    re.compile(r"\b(?:[A-Za-z]+ )?roll:\s*\d+\b", re.IGNORECASE),
    re.compile(r"\bvs\.?\s*(?:AC|DC)\s*\d+\b", re.IGNORECASE),
    # A difficulty told in the story (build97's Tavern Start: "The box is trapped with a poison needle (DC 13
    # Investigation to spot)"): the check, its skill and its number are the table's, never the narration's.
    re.compile(r"(?<!vs )(?<!vs\. )\bDC\s*\d+(?:\s+[A-Z][a-z]+(?: \([A-Z][a-z ]+\))?)?", re.IGNORECASE),
    # The VTT's own result lines, copied into the narration (build94's suite, Down the Silverrun: "Ansel Brook attacks
    # Gorm Hammerlee (rolled 8): hit, 9 damage; 2 HP left." for an attack the VTT never made): the roll, the damage
    # and the hit points left.
    re.compile(r"\(rolled \d+\)", re.IGNORECASE),
    # A test's result as the VTT tells it (rollStep.ts: "Garrow Venn: Perception (medium). Rolled 17 against 15:
    # succeeds."), written by a story turn itself (run100's Tavern Start, chat 384aeff4: Ysolde Varrin's turn was that
    # line, for a test no one made, and was saved as hers).
    re.compile(r"\brolled \d+ against \d+\b", re.IGNORECASE),
    re.compile(r"(?<![\w+-])\d+ damage\b", re.IGNORECASE),
    re.compile(r"\b\d+ (?:HP|hit points?) left\b", re.IGNORECASE),
    # A roll called for (build96's Tavern Start: "Anyone watching him: make an Insight check", "Whoever holds a candle
    # close: roll Investigation"): the table decides who rolls what, never the story. Initiative stays the GM's call.
    re.compile(r"\b[Rr]oll (?:for |an? )?(?!Initiative\b)[A-Z][a-z]+(?: [A-Z][a-z]+)?\b"),
    re.compile(r"\b[Mm]ak(?:e|es|ing) (?:an? |your )?[A-Z][a-z]+(?: \([A-Z][a-z ]+\))? (?:check|save|saving throw)\b"),
)
#: "Brenna gets 11": a result, but only in a reply that mentions rolling (else a price, a count).
_RESULT = re.compile(r"\b[A-Z][\w'\u2019-]* gets? (?:a )?\d+\b")


def invented_rolls(text: str) -> list[str]:
    """The spans of dice a model wrote itself, in the order the patterns find them; [] for none."""
    from zephyrex.extensions.ai_chat.Prompt import story_text  # type: ignore[import-not-found]

    answer = str(story_text(text))
    found: list[str] = []
    patterns = [*_PATTERNS, *([_RESULT] if re.search(r"\broll", answer, re.IGNORECASE) else [])]
    for pattern in patterns:
        for match in pattern.finditer(answer):
            span = match.group(0).strip()
            if span and span not in found:
                found.append(span)
    return found
