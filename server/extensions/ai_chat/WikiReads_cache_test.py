# SPDX-License-Identifier: AGPL-3.0-or-later
"""The short-lived caches of two wiki reads (WikiReads._KNOWN, _MATCHING): a round's decision routes read each once."""

from __future__ import annotations

from typing import Any

from zephyrex.extensions.ai_chat import WikiReads  # type: ignore[import-not-found]


def test_a_fresh_answer_is_kept_and_forget_turns_drops_it() -> None:
    cache: dict[Any, tuple[float, Any]] = {}
    assert WikiReads.kept(cache, "k") == (False, None)
    WikiReads.keep(cache, "k", {"party": ["a"]})
    assert WikiReads.kept(cache, "k") == (True, {"party": ["a"]})
    WikiReads.keep(WikiReads._KNOWN, "k", 1)
    WikiReads.keep(WikiReads._MATCHING, "k", 2)
    WikiReads.keep(WikiReads.BUILDS, "k", 3)
    WikiReads.forget_turns()
    assert WikiReads._KNOWN == {} and WikiReads._MATCHING == {} and WikiReads.BUILDS == {}


def test_a_stale_answer_is_read_again(monkeypatch: Any) -> None:
    cache: dict[Any, tuple[float, Any]] = {}
    WikiReads.keep(cache, "k", 1)
    later = WikiReads.monotonic() + WikiReads.READ_SECONDS + 1
    monkeypatch.setattr(WikiReads, "monotonic", lambda: later)
    assert WikiReads.kept(cache, "k") == (False, None)


def test_a_write_drops_the_stale_answers(monkeypatch: Any) -> None:
    cache: dict[Any, tuple[float, Any]] = {}
    WikiReads.keep(cache, "old", 1)
    later = WikiReads.monotonic() + WikiReads.READ_SECONDS + 1
    monkeypatch.setattr(WikiReads, "monotonic", lambda: later)
    WikiReads.keep(cache, "new", 2)
    assert list(cache) == ["new"]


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
