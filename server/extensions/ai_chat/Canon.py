# SPDX-License-Identifier: AGPL-3.0-or-later
"""Canon warnings (docs/DESIGN.md, Canon warnings; the operator, 2026-11-21).

A line is checked against the canon in reach by the decision model: yellow when it likely
contravenes established canon, red when it flagrantly breaks in-universe canon. The twin of
client/src/features/chat/canon.ts, held to contract/canon-cases.json.
"""

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import REPOSITORY_ROOT  # type: ignore[import-not-found]

_CASES: dict[str, Any] = json.loads((REPOSITORY_ROOT / "contract" / "canon-cases.json").read_text())
NONE: str = _CASES["none_option"]


def canon_state(speaker: str, line: str, facts: Sequence[Mapping[str, str]]) -> str:
    """The scene the decision model reads: the canon in reach, numbered, then who speaks and the line."""
    listed = "\n".join(
        f"{index + 1}. {fact['title']}: {fact['text'].strip()[: _CASES['fact_characters']]}"
        for index, fact in enumerate(facts[: _CASES["max_facts"]])
    )
    canon = f"{_CASES['setting_heading']}\n{listed or _CASES['no_facts']}"
    return f"{canon}\n\n{_CASES['line_heading']}\n{speaker}: {line.strip()}"


def invariant_facts(people: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Each person's invariants as one canon fact, once per person (the operator, 2026-11-28: NPCs have lines they
    never cross): "Brannoc never crosses: Never strikes a child; Never breaks a sworn oath." A person without, none."""
    facts: list[dict[str, str]] = []
    seen: set[str] = set()
    for person in people:
        never = [str(line).strip() for line in person.get("invariants") or [] if str(line).strip()]
        key = str(person.get("id") or person.get("name") or "")
        if not never or not person.get("name") or key in seen:
            continue
        seen.add(key)
        title = str(_CASES["invariants_title"]).replace("{{name}}", str(person["name"]))
        facts.append({"title": title, "id": str(person.get("id") or ""), "text": "; ".join(never)})
    return facts


def canon_questions(facts: Sequence[Mapping[str, str]]) -> dict[str, dict[str, Any]]:
    """The questions: established canon, in-universe canon, and which fact it conflicts with."""
    titles = list(dict.fromkeys(fact["title"] for fact in facts[: _CASES["max_facts"]]))
    questions = _CASES["questions"]
    asked: dict[str, dict[str, Any]] = {
        "established": {
            "type": "choice",
            "instructions": questions["established"],
            "criteria": _CASES["established_levels"],
        },
        "universe": {"type": "choice", "instructions": questions["universe"], "criteria": _CASES["universe_levels"]},
    }
    # Which fact, only when there is one to name: a choice of "none" alone was refused (strands-e2b-v2 needs two
    # options; Self Hosted AI's A/B, 2026-12-04: six canon rows, HTTP 422). No fact asked reads as none (canon_verdict).
    if titles:
        asked["fact"] = {"type": "choice", "instructions": questions["fact"], "criteria": [*titles, NONE]}
    return asked


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w{3,}", text.lower()))


def fact_words(fact: Mapping[str, str], line: str) -> str:
    """The fact in its record's own words: its name and the sentence nearest the line (most words shared;
    the first on a tie)."""
    sentences = [one for one in re.split(r"(?<=[.!?])\s+", fact["text"].strip()) if one.strip()] or [""]
    wanted = _words(line)
    best = max(enumerate(sentences), key=lambda pair: (len(_words(pair[1]) & wanted), -pair[0]))[1]
    return f"{fact['title']}: {best[: _CASES['quote_characters']]}"


def canon_verdict(answers: Mapping[str, Any], facts: Sequence[Mapping[str, str]], line: str = "") -> dict[str, Any]:
    """The flag from the decision model's answers: red for a flagrant break, yellow for a likely
    contradiction, else none; with the fact it picked in its record's own words. Why goes with it after
    (canon_notice)."""

    def sure(key: str) -> float:
        """How sure the model is of the line breaking canon on this question: its probability for the second
        option (contradicts, flagrant), 0 for the first or no answer. No probability counts as sure."""
        answer = answers.get(key)
        levels = _CASES["established_levels" if key == "established" else "universe_levels"]
        if not isinstance(answer, Mapping) or answer.get("choice") != levels[1]:
            return 0.0
        probability = answer.get("probability")
        return float(probability) if isinstance(probability, (int, float)) else 1.0

    chosen = answers.get("fact")
    title = chosen["choice"] if isinstance(chosen, Mapping) and chosen.get("choice") not in (None, NONE) else None
    fact = next((one for one in facts if one["title"] == title), None) if title is not None else None
    if sure("universe") >= _CASES["red_at"]:
        verdict = "red"
    elif sure("established") >= _CASES["contradicts_at"] or sure("universe") >= _CASES["flagrant_at"]:
        verdict = "yellow"
    else:
        return {"level": "none", "fact": None, "record_name": None, "record_id": None}
    record = fact is not None and bool(fact.get("id"))
    return {
        "level": verdict,
        "fact": fact_words(fact, line) if fact is not None else None,
        "record_name": fact["title"] if record and fact is not None else None,
        "record_id": fact["id"] if record and fact is not None else None,
    }


def why_messages(speaker: str, line: str, fact: str | None) -> list[dict[str, str]]:
    """What the summary model is asked: what specifically the line gets wrong against the fact."""
    canon = fact or str(_CASES["why_setting"])
    return [
        {"role": "system", "content": str(_CASES["why_prompt"]).replace("{{fact}}", canon)},
        {"role": "user", "content": f"{speaker}: {line.strip()}"},
    ]


def read_why(answer: str) -> str | None:
    """The summary model's sentence, its thinking and quotes taken off; None for NONE or nothing."""
    from zephyrex.extensions.ai_chat.Prompt import story_text  # type: ignore[import-not-found]

    text = str(story_text(answer)).strip().strip("\"“”'").strip()
    if not text or text.upper().startswith(str(_CASES["why_none"])):
        return None
    return text[: int(_CASES["why_characters"])]


def canon_notice(verdict: Mapping[str, Any], why: str | None) -> dict[str, Any]:
    """The notice: the flag with what specifically differs, or none (never a vague warning)."""
    if verdict["level"] == "none" or why is None:
        return {"level": "none", "fact": None, "record_name": None, "record_id": None, "reason": ""}
    return {**verdict, "reason": why}
