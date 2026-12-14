# SPDX-License-Identifier: AGPL-3.0-or-later
"""The fight question reads the scene, not one line (the operator, 2026-11-25: "What did it send the decision model
that it started combat?": "Garrow Blackthorn cuts in sharply." alone, chat 921f190d 07:37:41, read as a blade)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import zephyrex.extensions.ai_chat.BLL_AI_Chat as chat_module  # type: ignore[import-not-found]
from zephyrex.extensions.ai_chat import BLL_AI_Combat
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


def test_a_fights_end_is_never_read_from_a_fragment_or_a_system_line() -> None:
    # run105b, chat beda8ccf: two "_Success_" lines read as travelling ended the brawl with no one down; "VTT: This
    # turn is not yet complete." was read too.
    from zephyrex.extensions.ai_chat.BLL_AI_Combat import telling

    def row(id_: str, parent: str | None, text: str, channel: str = "ic") -> SimpleNamespace:
        return SimpleNamespace(id=id_, parent_id=parent, role="narrator", channel=channel, swipes=[text], swipe_index=0)

    rows = [
        row("r", None, "Fennick Quill attacks the watchman: 3 damage.", channel="roll"),
        row("a", "r", "_Success_"),
        row("b", "a", "VTT: This turn is not yet complete.", channel="system"),
    ]
    assert telling(rows[-1], rows, "r") == ""
    assert telling(rows[1], rows, None) == ""
    kept = [*rows, row("c", "b", "The landlady's cudgel comes down hard on his shoulder.")]
    assert telling(kept[-1], kept, "r") == "The landlady's cudgel comes down hard on his shoulder."


def test_a_line_read_once_is_not_read_again_for_the_fights_end(monkeypatch: Any) -> None:
    # run105b, chat 5c70f69b: one calm line read at 05:18:25 and again at 05:19:47 made the streak of two that ended
    # the betrayal fight with no one down. The second check of the same line asks nothing and ends nothing.
    import asyncio

    from zephyrex.extensions.ai_chat.BLL_AI_Combat import CALM_READS

    line = SimpleNamespace(
        id="calm-1",
        parent_id=None,
        role="narrator",
        channel="ic",
        swipes=["Ysolde keeps out of reach."],
        swipe_index=0,
        created_at="1",
    )
    asked = SimpleNamespace(leaf_id="calm-1", since_id=None)
    decided: list[str] = []
    ended: list[str] = []

    class Messages:
        def __init__(self, **_: Any) -> None: ...

        def list(self, **_: Any) -> list[Any]:
            return [line]

    class Chats:
        def __init__(self, **_: Any) -> None: ...

        async def _decide(self, purpose: str, *_: Any) -> dict[str, Any]:
            decided.append(purpose)
            return {"over": {"choice": "sneaking or watching", "probability": 0.9}}

    async def end(*args: Any) -> None:
        ended.append(str(args[-1]))

    monkeypatch.setattr(chat_module, "ChatMessageManager", Messages)
    monkeypatch.setattr(chat_module, "AIChatManager", Chats)
    monkeypatch.setattr("zephyrex.extensions.AbstractExtensionProvider.loaded_ability", lambda *_: object())
    monkeypatch.setattr(BLL_AI_Combat, "_called", lambda _ability, *args: end(*args))
    CALM_READS.set("enc-same", 0)
    CALM_READS.set("enc-same:line", "")
    combat = BLL_AI_Combat.CombatCheckManager.__new__(BLL_AI_Combat.CombatCheckManager)
    combat.model_registry = None
    first = asyncio.run(combat._over(asked, SimpleNamespace(id="chat"), "gm", "enc-same"))
    again = asyncio.run(combat._over(asked, SimpleNamespace(id="chat"), "gm", "enc-same"))
    assert (first, again) == (False, False)
    assert decided == ["Combat: over"], "the same line is asked about once"
    assert ended == []


def test_a_fight_with_a_blow_this_round_or_the_last_is_never_read_as_over() -> None:
    # Zephyrex VTT 100baaf (quiet_rounds): a blow in the current round or the last reads 0, and the fight goes on
    # however calm the latest line reads; nothing is asked of the decider.
    import asyncio

    combat = BLL_AI_Combat.CombatCheckManager.__new__(BLL_AI_Combat.CombatCheckManager)
    combat.model_registry = None
    asked = SimpleNamespace(leaf_id="calm-1", since_id=None)
    going = {"id": "enc-hot", "status": "running", "quiet_rounds": 0}
    assert asyncio.run(combat._over(asked, SimpleNamespace(id="chat"), "gm", "enc-hot", going)) is False


def test_a_fight_the_vtt_says_is_over_by_its_sides_is_ended_with_nothing_read(monkeypatch: Any) -> None:
    # Zephyrex VTT 5c2e124 (over_by_sides): run105e's chaos, seven rounds with no one hostile. The VTT's word ends it,
    # even in a round with a blow; nothing is asked of the decider. A non-GM's false leaves it to the rest.
    import asyncio

    ended: list[str] = []

    async def end(*args: Any) -> None:
        ended.append(str(args[-1]))

    monkeypatch.setattr("zephyrex.extensions.AbstractExtensionProvider.loaded_ability", lambda *_: object())
    monkeypatch.setattr(BLL_AI_Combat, "_called", lambda _ability, *args: end(*args))
    combat = BLL_AI_Combat.CombatCheckManager.__new__(BLL_AI_Combat.CombatCheckManager)
    combat.model_registry = None
    asked = SimpleNamespace(leaf_id="calm-1", since_id=None)
    sides = {"id": "enc-sides", "status": "running", "quiet_rounds": 0}
    sides |= {"over_by_sides": True, "over_reason": "no_hostiles"}
    assert asyncio.run(combat._over(asked, SimpleNamespace(id="chat"), "gm", "enc-sides", sides)) is True
    assert ended == ["enc-sides"]
    standing = {**sides, "over_by_sides": False, "over_reason": None}
    assert asyncio.run(combat._over(asked, SimpleNamespace(id="chat"), "gm", "enc-sides", standing)) is False
    assert ended == ["enc-sides"]


def test_a_seat_line_at_only_the_fallen_is_a_held_turn(monkeypatch: Any) -> None:
    # scen183's jump-the-watchman, 2026-12-11: "attacks the watchman with his shortsword" at The Quay Watchman, out of
    # the fight, ten times over; the turn stayed the seat's and the fight never ended.
    import asyncio

    order = {
        "combatants": [
            {"person_id": "watch", "name": "The Quay Watchman", "is_defeated": True},
            {"person_id": "mags", "name": "Mags Thornbury", "is_defeated": False},
        ]
    }

    async def read(*_args: Any) -> dict[str, Any]:
        return order

    monkeypatch.setattr("zephyrex.extensions.AbstractExtensionProvider.loaded_ability", lambda *_: object())
    monkeypatch.setattr(BLL_AI_Combat, "_called", lambda _ability, *args: read(*args))
    monkeypatch.setattr(
        "zephyrex.extensions.ai_chat.WikiReads.world_entities_by_id",
        lambda *_: [{"id": "mags", "name": "Mags Thornbury", "unnamed_as": "the barrel-armed landlady"}],
    )
    turn = BLL_AI_Combat.CombatTurnManager.__new__(BLL_AI_Combat.CombatTurnManager)
    turn.model_registry = None
    targets = {"targets": [{"person_id": "mags", "name": "Mags Thornbury", "hostile": True}]}
    fallen = asyncio.run(turn._at_the_fallen("gm", "enc", "Attacks the watchman with his shortsword", targets))
    assert fallen is True
    # One still standing that the line names is struck at, not held.
    both = "Attacks the watchman, then Mags Thornbury"
    assert asyncio.run(turn._at_the_fallen("gm", "enc", both, targets)) is False
    assert asyncio.run(turn._at_the_fallen("gm", "enc", "Looks around the quay", targets)) is False


def test_a_line_whose_weapon_cant_reach_its_target_says_so() -> None:
    # scen184's jump-the-watchman, 2026-12-12: a shortsword at a watchman across the room "matched nothing" ten rounds.
    answers = {
        "action": {"choice": "Shortsword", "probability": 0.84},
        "target": {"choice": "The Quay Watchman", "probability": 0.87},
    }
    options = {
        "actions": [
            {"id": "sword", "needs_target": True, "targets": ["brannoc"]},
            {"id": "bow", "needs_target": True, "targets": ["brannoc", "watch"]},
        ],
        "targets": [{"person_id": "watch", "name": "The Quay Watchman"}, {"person_id": "brannoc", "name": "Brannoc"}],
    }
    by_action = {"Shortsword": "sword", "Shortbow": "bow"}
    by_target = {"The Quay Watchman": "watch", "Brannoc": "brannoc"}
    far = BLL_AI_Combat.out_of_reach(answers, options, by_action, by_target)
    assert far == "The Quay Watchman, with the Shortsword"
    bow = {**answers, "action": {"choice": "Shortbow", "probability": 0.9}}
    assert BLL_AI_Combat.out_of_reach(bow, options, by_action, by_target) is None
    unsure = {**answers, "target": {"choice": "The Quay Watchman", "probability": 0.2}}
    assert BLL_AI_Combat.out_of_reach(unsure, options, by_action, by_target) is None


def test_a_sure_target_out_of_reach_is_never_swapped_for_a_question() -> None:
    # scen199's jump-the-watchman, 2026-12-14: "attacks the watchman", sure at 0.97 and out of the shortsword's reach,
    # was asked as "Whom does Fennick Quill strike?" among those in reach, and the blow landed on Corin Ashvale.
    assert BLL_AI_Combat.unpicked_turn(
        ["Corin Ashvale", "Brakka"], False, "The Quay Watchman, with the Shortsword"
    ) == (
        "out of reach",
        "The Quay Watchman, with the Shortsword",
    )
    assert BLL_AI_Combat.unpicked_turn(["Corin Ashvale", "Brakka"], True, None) == ("the target is down", None)
    assert BLL_AI_Combat.unpicked_turn(["Corin Ashvale", "Brakka"], False, None) == (
        "which target",
        ["Corin Ashvale", "Brakka"],
    )
    assert BLL_AI_Combat.unpicked_turn(["Corin Ashvale"], False, None) == ("the line describes no action", None)
