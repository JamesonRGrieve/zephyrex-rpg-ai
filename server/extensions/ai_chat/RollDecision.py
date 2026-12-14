# SPDX-License-Identifier: AGPL-3.0-or-later
"""Whether a character's action needs a roll, and which (the operator, 2026-11-21; DESIGN's needs_roll):
a choice among the campaign's system pack's options (the VTT's test_options for the acting character)
sheet or no sheet; with no system, no roll at all.

The twin of client/src/features/chat/rollDecision.ts, held to contract/roll-decision-cases.json.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]

DECIDE_ROLL: dict[str, Any] = CONTRACT["decide_roll"]


def is_speech(line: str) -> bool:
    """Whether a line is only speech (``Name (to X): "…"`` on every line): words alone are never rolled."""
    lines = [one.strip() for one in line.split("\n") if one.strip()]
    return bool(lines) and all(re.match(r"[^\"“(]*\([^)]*\)\s*:", one) for one in lines)


def is_attempt(line: str) -> bool:
    """Whether a line plainly attempts something uncertain: a do line, not speech, with an attempt word in it. It
    decides only whether "no roll" is offered (the model picks the test outright), never whether the model is asked
    (the operator, 2026-11-25: "a roll should've been triggered and didn't": "kneels to press a palm to the dusty
    floorboards, feeling for cold spots" had no attempt word, so no decision model was ever asked)."""
    if is_speech(line):
        return False
    words = re.split(r"[^\w']+|[\d_]+", line.lower())
    return any(word in words for word in DECIDE_ROLL["attempt_words"])


def roll_questions(
    options: Mapping[str, Any] | None, mode: str, actor: str, attempt: bool = False, speech: bool = False
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, str]]]:
    """The decision model's questions, and what each option picks. An attempt (is_attempt) is asked only which test
    (and how hard). Any other line is first asked which kind of thing it is ("gate": the rule's kinds and the everyday
    ones, contract decide_roll.gate_kinds), and which test separately, among the tests only: a roll is made when the
    kind isn't an ordinary one (roll_pick; the operator, 2026-11-26: "TRY OTHER QUESTIONS, OTHER CONTEXT INJECTION").
    ``speech`` is no longer read (the gate's kinds hold action and words alike). Outside rules as written (``mode``
    narrative or hybrid) an attempt goes through the gate too, so it may be no roll (contract
    decide_roll.$narrative_roll_kinds)."""
    del speech
    if mode != "mechanical":
        attempt = False
    which = str(DECIDE_ROLL["attempt"] if attempt else DECIDE_ROLL["skill"]).replace("{{actor}}", actor)
    # Mechanics are never a model's: only the campaign's system's own tests, sheet or no sheet; with no
    # system, no roll and no question.
    if options is None:
        return {}, {}
    picks: dict[str, dict[str, str]] = {} if attempt else {DECIDE_ROLL["none"]: {"kind": "none"}}
    tests: dict[str, dict[str, str]] = {}
    for option in [*options["characteristics"], *options["skills"]]:
        if option["name"] not in tests:
            tests[option["name"]] = {"kind": "test", "name": option["slug"], "label": option["name"]}
    picks.update(tests)
    # Each option with what it covers, when the system's options have descriptions (contract decide_roll.$descriptions).
    known = dict(DECIDE_ROLL["descriptions"])
    told = {
        str(option["name"]): str(option.get("description") or "")
        for option in [*options["characteristics"], *options["skills"]]
    }
    described = {name: told.get(name) or str(known.get(name) or "") for name in tests}
    criteria: Any = described if any(described.values()) else list(tests)
    questions: dict[str, dict[str, Any]] = {}
    if not attempt:
        # Which kind of thing the turn is, the rule's kinds and the everyday ones together, action and words in one
        # list (contract decide_roll.$gate_kinds; the d1lab, 2026-11-26: AUC 0.92 against 0.49 for a yes/no gate, which
        # d1 answered 0.24-0.41 whatever the turn): a roll when the kind chosen isn't an ordinary one (roll_pick).
        questions["gate"] = {
            "type": "choice",
            "instructions": str(DECIDE_ROLL["gate_question"]).replace("{{actor}}", actor),
            "criteria": dict(DECIDE_ROLL["gate_kinds"]),
        }
    questions["roll"] = {"type": "choice", "instructions": which, "criteria": criteria}
    questions["difficulty"] = {
        "type": "choice",
        "instructions": DECIDE_ROLL["difficulty"],
        "criteria": [difficulty["slug"] for difficulty in options["difficulties"]],
    }
    return questions, picks


def kind_tests(roll: Mapping[str, Any], kind: str) -> dict[str, Any]:
    """The test question asked among only the tests the gate's kind is made with (contract decide_roll.kind_tests;
    scen187, 2026-12-12: a strongroom lock the gate read at 0.98 rolled Stealth among every test). Only the system's own
    tests: a kind none of whose tests the system has keeps the question as it was."""
    fits = list(DECIDE_ROLL["kind_tests"].get(kind) or [])
    criteria = roll["criteria"]
    if isinstance(criteria, Mapping):
        narrowed: Any = {name: criteria[name] for name in fits if name in criteria}
    else:
        narrowed = [name for name in fits if name in list(criteria)]
    return {**roll, "criteria": narrowed} if narrowed else dict(roll)


def attempt_stands(read: Mapping[str, Any] | None) -> bool:
    """Whether a line with an attempt word is a stated attempt: its deeds read as a kind that rolls, at the gate's
    certainty (scen199: climbing onto the bar to pour ale over his own head, lying or bluffing at 0.16, rolled
    Deception; scen190's lockbox, picking a lock at 0.98, rolls)."""
    gate = (read or {}).get("gate")
    if not isinstance(gate, Mapping):
        return False
    probability = gate.get("probability")
    sure = float(CONTRACT["decide_certainty"]["needs_roll: gate"])
    return (
        gate.get("choice") not in set(DECIDE_ROLL["gate_ordinary"])
        and isinstance(probability, (int, float))
        and probability >= sure
    )


def deeds_stand(first: Mapping[str, Any] | None, again: Mapping[str, Any] | None) -> bool:
    """Whether the gate's second reading, on a turn's deeds alone, stands over its first: when it answered, and at least
    as surely (scen199's landlady: paying for a table beside a question, asking at 0.51, slipping something unseen at
    0.30, rolled Sleight of Hand; combat-trip: a shove at 0.28 over talking at 0.25)."""

    def sure(answer: Mapping[str, Any] | None) -> float | None:
        gate = (answer or {}).get("gate")
        probability = gate.get("probability") if isinstance(gate, Mapping) else None
        return float(probability) if isinstance(probability, (int, float)) else None

    second = sure(again)
    if second is None:
        return False
    before = sure(first)
    return before is None or second >= before


def roll_pick(
    answers: Mapping[str, Any] | None,
    picks: Mapping[str, Mapping[str, str]],
    options: Mapping[str, Any] | None,
    mode: str = "mechanical",
) -> dict[str, str] | None:
    """What the answers pick, or None when the roll question named no option. Outside rules as written only the
    narrative roll kinds roll, and only at the narrative gate's certainty (contract
    decide_roll.$narrative_roll_kinds)."""
    # Asked first whether to roll at all (picks offer no roll): a roll only on a confident yes
    # (decide_certainty's "needs_roll: gate").
    if DECIDE_ROLL["none"] in picks:
        gate = (answers or {}).get("gate")
        if not isinstance(gate, Mapping) or "choice" not in gate:
            return None
        rules = mode == "mechanical"
        sure = float(CONTRACT["decide_certainty"]["needs_roll: gate" if rules else "needs_roll: gate narrative"])
        probability = gate.get("probability")
        ordinary = set(DECIDE_ROLL["gate_ordinary"])
        rolls = not rules and gate["choice"] not in set(DECIDE_ROLL["narrative_roll_kinds"])
        if gate["choice"] in ordinary or rolls or (isinstance(probability, (int, float)) and probability < sure):
            return {"kind": "none"}
    answer = (answers or {}).get("roll")
    if not isinstance(answer, Mapping) or "choice" not in answer:
        return None
    option = picks.get(str(answer["choice"]))
    if option is None:
        return None
    if option["kind"] == "none":
        return {"kind": "none"}
    asked = (answers or {}).get("difficulty")
    slugs = [difficulty["slug"] for difficulty in (options or {}).get("difficulties", [])]
    if isinstance(asked, Mapping) and asked.get("choice") in slugs:
        difficulty = str(asked["choice"])
    else:
        difficulty = str((options or {}).get("default_difficulty") or "")
    label = f"{option['label']} ({difficulty})"
    return {"kind": "test", "name": option["name"], "difficulty": difficulty, "label": label, "source": "system"}


def advantage_question(options: Mapping[str, Any] | None, actor: str, roll: str) -> dict[str, Any] | None:
    """The GM's discretion over a picked test (the operator, 2026-11-30): edge, none or hindrance, asked only where the
    system's test has advantage (test_kind d20-over: two d20s, the higher or the lower); None elsewhere."""
    if (options or {}).get("test_kind") != "d20-over":
        return None
    return {
        "type": "choice",
        "instructions": str(DECIDE_ROLL["advantage_question"]).replace("{{actor}}", actor).replace("{{roll}}", roll),
        "criteria": dict(DECIDE_ROLL["advantage_kinds"]),
    }


def advantage_pick(answer: Mapping[str, Any] | None) -> str | None:
    """ "advantage" or "disadvantage" on a confident call (decide_certainty's "needs_roll: advantage"), else None: a
    plain roll stays the default."""
    if not isinstance(answer, Mapping) or answer.get("choice") not in ("advantage", "disadvantage"):
        return None
    probability = answer.get("probability")
    sure = float(CONTRACT["decide_certainty"]["needs_roll: advantage"])
    if isinstance(probability, (int, float)) and probability < sure:
        return None
    return str(answer["choice"])


def light_outcome(total: int) -> str:
    """The light dice style's outcome for a total."""
    return next((str(band["outcome"]) for band in DECIDE_ROLL["light"]["bands"] if total >= band["at_least"]), "")


def social_at_seat(label: str, line: str, seat: str) -> bool:
    """Whether a test is someone else's words aimed at the player's character: a social test (contract
    decide_roll.social_tests) on a line that names the seat, by full or first name. A party member's words to the room
    are still their own check; what it brings never chooses for the seat (contract roll_stakes.seat_rule). The player
    decides how their character answers words (the operator, 2026-12-13: "Rolls that impede player agency? Do you even
    know how DnD works?", on the Barkeep's Persuasion of Quentin)."""
    social = any(label.strip().lower().startswith(one.lower()) for one in DECIDE_ROLL["social_tests"])
    if not seat.strip() or not social:
        return False
    first = seat.split()[0]
    forms = [seat.strip(), *([first] if len(first) >= 3 and first.lower() not in ("the", "a", "an") else [])]
    return any(re.search(rf"(?<![^\W_]){re.escape(form)}(?![^\W_])", line, re.IGNORECASE) for form in forms)
