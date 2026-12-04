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


class _FakeValkey:
    """Valkey's get, set (nx, ex), incr: enough for the shared caches and the world generation."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    def get(self, key: str) -> Any:
        return self.data.get(key)

    def set(self, key: str, value: Any, nx: bool = False, ex: int | None = None) -> bool:
        if nx and key in self.data:
            return False
        self.data[key] = value
        return True

    def incr(self, key: str) -> int:
        self.data[key] = int(self.data.get(key) or 0) + 1
        return int(self.data[key])


def _shared(monkeypatch: Any) -> _FakeValkey:
    fake = _FakeValkey()
    monkeypatch.setenv("VALKEY_URI", "redis://fake")
    monkeypatch.setattr(WikiReads, "_SHARED_BIN", [fake])
    monkeypatch.setattr(WikiReads, "_SHARED", [fake])
    WikiReads._GENERATION[0] = None
    return fake


def test_a_build_one_worker_kept_is_found_by_another(monkeypatch: Any) -> None:
    # The Tavern Start matrix on dev (2026-12-03): a round's routes land on different workers.
    _shared(monkeypatch)
    WikiReads.keep(WikiReads.BUILDS, ("u", "chat", 3), {"context": "built"})
    WikiReads.BUILDS.clear()  # another worker: nothing of its own
    assert WikiReads.kept(WikiReads.BUILDS, ("u", "chat", 3)) == (True, {"context": "built"})
    # The wiki read caches leave out the reading ability's id, a per-process number.
    WikiReads.keep(WikiReads._MATCHING, (111, "u", "camp", "the tankard"), {"world_entities": [1]})
    WikiReads._MATCHING.clear()
    assert WikiReads.kept(WikiReads._MATCHING, (222, "u", "camp", "the tankard")) == (True, {"world_entities": [1]})


def test_a_change_to_the_wiki_starts_the_shared_caches_over(monkeypatch: Any) -> None:
    _shared(monkeypatch)
    WikiReads.keep(WikiReads.BUILDS, ("u", "chat", 3), {"context": "old"})
    WikiReads.forget_turns()
    assert WikiReads.kept(WikiReads.BUILDS, ("u", "chat", 3)) == (False, None)


def test_a_worker_waits_for_the_build_another_is_making(monkeypatch: Any) -> None:
    fake = _shared(monkeypatch)
    key = ("u", "chat", 4)
    assert WikiReads.building(WikiReads.BUILDS, key) == (False, None)  # the first builds
    named = WikiReads._shared_key(WikiReads.BUILDS, key)
    import pickle

    fake.data[str(named)] = pickle.dumps({"context": "theirs"})
    assert WikiReads.building(WikiReads.BUILDS, key, wait=1.0) == (True, {"context": "theirs"})


def test_without_valkey_nothing_is_shared_or_awaited(monkeypatch: Any) -> None:
    monkeypatch.delenv("VALKEY_URI", raising=False)
    assert WikiReads.building(WikiReads.BUILDS, ("u", "c", 1)) == (False, None)
    WikiReads.keep(WikiReads.BUILDS, ("u", "c", 1), 5)
    assert WikiReads.kept(WikiReads.BUILDS, ("u", "c", 1)) == (True, 5)
