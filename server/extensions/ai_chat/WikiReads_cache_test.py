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
