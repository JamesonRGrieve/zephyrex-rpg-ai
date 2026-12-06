# SPDX-License-Identifier: AGPL-3.0-or-later
"""The fight question reads the scene, not one line (the operator, 2026-11-25: "What did it send the decision model
that it started combat?": "Garrow Blackthorn cuts in sharply." alone, chat 921f190d 07:37:41, read as a blade)."""

from __future__ import annotations

from types import SimpleNamespace

from zephyrex.extensions.ai_chat.BLL_AI_Combat import start_state  # type: ignore[import-not-found]


def _line(id_: str, parent: str | None, text: str, channel: str = "ic") -> SimpleNamespace:
    return SimpleNamespace(id=id_, parent_id=parent, channel=channel, swipes=[text], swipe_index=0)


def test_the_lines_before_it_along_its_branch_latest_last() -> None:
    rows = [
        _line("a", None, 'Thorne Ashby-Marsh (to everyone): "She had many suitors, did she?"'),
        _line("b", "a", "A human heir flinches at the question."),
        _line("q", "b", "What do I see?", channel="gm"),
        _line("c", "q", "Garrow Blackthorn cuts in sharply."),
        _line("x", "a", "A line on another branch."),
    ]
    # The fight question reads the latest line alone by default now (contract combat_turn.start_lines 1, Self Hosted
    # AI's calibration, 2026-12-04); a count still reads that many lines along the branch.
    assert start_state(rows, rows[3]) == "Latest line: Garrow Blackthorn cuts in sharply."
    state = start_state(rows, rows[3], 6)
    assert state.split("\n") == [
        "Before:",
        'Thorne Ashby-Marsh (to everyone): "She had many suitors, did she?"',
        "A human heir flinches at the question.",
        "",
        "Latest line: Garrow Blackthorn cuts in sharply.",
    ]


def test_it_holds_no_more_than_its_count() -> None:
    rows = [_line(str(index), str(index - 1) if index else None, f"Line {index}.") for index in range(10)]
    assert start_state(rows, rows[-1], 3).split("\n") == ["Before:", "Line 7.", "Line 8.", "", "Latest line: Line 9."]
    assert start_state(rows[:1], rows[0]) == "Latest line: Line 0."


def test_a_fights_end_is_judged_over_the_whole_telling() -> None:
    # build97's Tavern Start, 2026-12-04: one narration saved as many lines, its calm tail alone read as the fight's
    # end; twelve encounters ended in round 1 with no one down.
    from zephyrex.extensions.ai_chat.BLL_AI_Combat import telling

    def row(id_: str, parent: str | None, text: str, role: str = "character") -> SimpleNamespace:
        return SimpleNamespace(id=id_, parent_id=parent, role=role, channel="ic", swipes=[text], swipe_index=0)

    rows = [
        row("p", None, "Fennick Quill hurls a tankard at the half-orc.", role="user"),
        row("r", "p", "Fennick Quill attacks Brannoc: 7 damage.", role="system"),
        row("a", "r", "Brannoc Two-Fists roars and swings a fist at Fennick."),
        row("b", "a", "The fire sputters in the damp room.", role="narrator"),
    ]
    told = telling(rows[-1], rows, "r")
    assert told == "Brannoc Two-Fists roars and swings a fist at Fennick.\nThe fire sputters in the damp room."
    # Without the roll it follows (a person's own line), the line alone.
    assert telling(rows[-1], rows, None) == "The fire sputters in the damp room."


def test_a_telling_of_holds_alone_is_no_read_of_the_fights_end() -> None:
    # run104's chaos-corin (chat 74181e43): two narrations of "The white-haired letter-writer holds." read calm, and the
    # fight ended with the half-orc on 1 HP.
    from zephyrex.extensions.ai_chat.BLL_AI_Combat import only_holds

    assert only_holds("The white-haired letter-writer holds.")
    assert only_holds("Mags Thornbury holds.\nTobin Reddle holds.")
    assert not only_holds("")
    assert not only_holds("Mags sets down her cudgel. The room quiets. Everyone holds.")
    assert not only_holds("Mags Thornbury holds.\nThe half-orc slumps against the bar, done.")
