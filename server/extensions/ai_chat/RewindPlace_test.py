# SPDX-License-Identifier: AGPL-3.0-or-later
"""A rewound campaign's place: the latest location banner on the branch up to the line the story goes on from
(build89's suite, The Lair of Ashmaw's beetle-fight fork: the party stayed where the main line had gone, and the fight
found no foe)."""

from datetime import UTC, datetime
from types import SimpleNamespace

from zephyrex.extensions.ai_chat.BLL_AI_Chat import began_after, place_on_branch  # type: ignore[import-not-found]


def _line(id_: str, parent: str | None, text: str) -> SimpleNamespace:
    return SimpleNamespace(id=id_, parent_id=parent, swipes=[text], swipe_index=0)


ROWS = [
    _line("a", None, "[location: The Slag Heaps | Emberdeep]\nHeat shimmers over the slag."),
    _line("b", "a", "Lyss Underbough creeps between the heaps."),
    _line("c", "b", "[location: Ashmaw's Hoard | Emberdeep]\nGold glitters in the dark."),
    _line("d", "c", "Tharok Emberhide bows low to the wyrmling."),
    # The fork: another line under b, beside c.
    _line("e", "b", "Lyss Underbough throws a stone at the nearest fire beetle."),
]


def test_the_place_is_the_latest_banner_on_the_branch_up_to_the_line() -> None:
    assert (place_on_branch(ROWS, "d") or "").startswith("[location: Ashmaw's Hoard")
    # The fork's branch never reached the hoard.
    assert (place_on_branch(ROWS, "e") or "").startswith("[location: The Slag Heaps")
    assert (place_on_branch(ROWS, "b") or "").startswith("[location: The Slag Heaps")


def test_no_banner_on_the_branch_is_no_place() -> None:
    assert place_on_branch([_line("x", None, "Rain on the road.")], "x") is None
    assert place_on_branch(ROWS, None) is None
    assert place_on_branch(ROWS, "missing") is None


def test_a_fight_begun_after_the_moment_is_the_left_branchs() -> None:
    # build91's suite, Down the Silverrun: the first fork's fight still ran at the second fork.
    line = datetime(2026, 12, 1, 22, 40, tzinfo=UTC)
    assert began_after("2026-12-01T22:41:00Z", line)
    assert began_after("2026-12-01T22:41:00", datetime(2026, 12, 1, 22, 40))
    assert not began_after("2026-12-01T20:34:50+00:00", line)
    assert not began_after(None, line) and not began_after("not a time", line) and not began_after("2026", None)
