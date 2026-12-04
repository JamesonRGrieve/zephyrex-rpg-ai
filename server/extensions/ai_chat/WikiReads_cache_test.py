# SPDX-License-Identifier: AGPL-3.0-or-later
"""The world reads every worker shares (WikiReads' SharedMemos): a round's decision routes read each once, and a change
rpg-ai makes to the wiki starts them over (forget_turns)."""

from __future__ import annotations

from typing import Any

from zephyrex.extensions.ai_chat import WikiReads  # type: ignore[import-not-found]


def test_the_known_names_are_read_once_until_the_wiki_changes(monkeypatch: Any) -> None:
    reads: list[str] = []

    def known_names(_registry: Any, _requester: str, campaign_id: str) -> dict[str, Any]:
        reads.append(campaign_id)
        return {"party": ["pc1"]}

    monkeypatch.setattr(WikiReads, "loaded_ability", lambda *_args: known_names)
    people = [{"id": "pc1", "kind": "person", "name": "Fennick"}, {"id": "npc", "kind": "person", "name": "Mags"}]
    first = WikiReads.naming_for(None, "u", "camp", people)
    again = WikiReads.naming_for(None, "u", "camp", people)
    assert first == again and reads == ["camp"]
    assert [one["known"] for one in first] == [True, False]
    WikiReads.forget_turns()
    WikiReads.naming_for(None, "u", "camp", people)
    assert reads == ["camp", "camp"]


def test_a_shared_key_is_the_same_in_every_worker() -> None:
    # Never an object's id (another worker's differs): the same parts give the same key.
    assert WikiReads.memo_key("u", "camp", "text") == WikiReads.memo_key("u", "camp", "text")
    assert WikiReads.memo_key("u", "camp", "text") != WikiReads.memo_key("u", "camp", "other")


def test_forget_turns_clears_every_memo() -> None:
    for memo in WikiReads.MEMOS:
        memo.set("k", 1)
    WikiReads.forget_turns()
    assert all(memo.get("k") is None for memo in WikiReads.MEMOS)


def test_a_world_unread_for_a_while_is_let_go(monkeypatch: Any) -> None:
    ansel = {"id": "e1", "name": "Ansel"}
    pages: dict[str, Any] = {"world_entities": [ansel], "next": None}
    monkeypatch.setattr(WikiReads, "loaded_ability", lambda *_args: lambda *_a, **_k: pages)
    assert WikiReads.world_entities_page(None, "u", "camp-a") == [ansel]
    assert ("u", "camp-a") in WikiReads._WORLD
    later = WikiReads.monotonic() + WikiReads.WORLD_IDLE_SECONDS + 1
    monkeypatch.setattr(WikiReads, "monotonic", lambda: later)
    WikiReads.world_entities_page(None, "u", "camp-b")
    assert ("u", "camp-a") not in WikiReads._WORLD and ("u", "camp-b") in WikiReads._WORLD
