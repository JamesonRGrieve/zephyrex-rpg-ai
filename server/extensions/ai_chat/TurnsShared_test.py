# SPDX-License-Identifier: AGPL-3.0-or-later
"""Turns shared across workers (Turns.begin_turn, turn_now, stop_now) on a stand-in for Valkey: a turn one worker runs
is followed, replayed from 0, refused a second start and stopped from any other (the operator, 2026-12-01: several
workers on dev's 8 cores)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from zephyrex.extensions.ai_chat import Turns  # type: ignore[import-not-found]

BEAT = "event: heartbeat\ndata: {}\n\n"


class _PubSub:
    def __init__(self, server: _Valkey) -> None:
        self.server = server
        self.queue: asyncio.Queue[str] = asyncio.Queue()
        self.channels: set[str] = set()

    async def subscribe(self, channel: str) -> None:
        self.channels.add(channel)
        self.server.listeners.setdefault(channel, []).append(self)

    async def unsubscribe(self, channel: str) -> None:
        self.channels.discard(channel)
        self.server.listeners[channel].remove(self)

    async def get_message(self, ignore_subscribe_messages: bool = True, timeout: float = 1.0) -> dict[str, str] | None:
        try:
            return {"data": await asyncio.wait_for(self.queue.get(), timeout=timeout)}
        except TimeoutError:
            return None

    async def aclose(self) -> None:
        return None


class _Valkey:
    """The commands Turns uses, in memory."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.hashes: dict[str, dict[str, str]] = {}
        self.lists: dict[str, list[str]] = {}
        self.listeners: dict[str, list[_PubSub]] = {}

    async def get(self, key: str) -> str | None:
        return self.values.get(key)

    async def set(self, key: str, value: str, nx: bool = False, ex: int | None = None) -> bool:
        if nx and key in self.values:
            return False
        self.values[key] = value
        return True

    async def delete(self, key: str) -> None:
        self.values.pop(key, None)

    async def expire(self, key: str, seconds: int) -> None:
        return None

    async def hset(self, key: str, mapping: dict[str, str]) -> None:
        self.hashes.setdefault(key, {}).update(mapping)

    async def hsetnx(self, key: str, field: str, value: str) -> bool:
        held = self.hashes.setdefault(key, {})
        if field in held:
            return False
        held[field] = value
        return True

    async def hgetall(self, key: str) -> dict[str, str]:
        return dict(self.hashes.get(key, {}))

    async def rpush(self, key: str, value: str) -> None:
        self.lists.setdefault(key, []).append(value)

    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        return list(self.lists.get(key, [])[start:])

    async def publish(self, channel: str, message: str) -> int:
        for one in self.listeners.get(channel, []):
            one.queue.put_nowait(message)
        return len(self.listeners.get(channel, []))

    def pubsub(self) -> _PubSub:
        return _PubSub(self)


def _error(error: BaseException) -> str:
    return f"event: error\ndata: {error}\n\n"


async def _collect(turn: Any) -> list[str]:
    return [piece async for piece in turn.follow(0, BEAT, 0.2)]


def test_a_turn_run_by_one_worker_is_followed_and_replayed_by_another(monkeypatch: Any) -> None:
    server = _Valkey()
    monkeypatch.setattr(Turns, "_valkey", lambda: server)

    async def go() -> None:
        async def run() -> AsyncIterator[str]:
            async def pieces() -> AsyncIterator[str]:
                for word in ("one", "two", "three"):
                    await asyncio.sleep(0.01)
                    yield f"event: token\ndata: {word}\n\n"

            return pieces()

        started = await Turns.begin_turn("u1", "c1", run, BEAT, _error, "stopped")
        assert started is not None
        assert await Turns.begin_turn("u1", "c1", run, BEAT, _error, "stopped") is None
        seen = await Turns.turn_now("u1", "c1")
        assert seen is not None
        live = await _collect(seen)
        assert [piece.split("data: ")[1].strip() for piece in live] == ["one", "two", "three"]
        again = await Turns.turn_now("u1", "c1")
        assert again is not None and again.done
        assert await _collect(again) == live

    asyncio.run(go())


def test_stop_asked_of_any_worker_interrupts_the_turn(monkeypatch: Any) -> None:
    server = _Valkey()
    monkeypatch.setattr(Turns, "_valkey", lambda: server)

    async def go() -> None:
        async def run() -> AsyncIterator[str]:
            async def pieces() -> AsyncIterator[str]:
                yield 'event: stage\ndata: {"stage": "generating"}\n\n'
                await asyncio.sleep(30)
                yield "never"

            return pieces()

        await Turns.begin_turn("u1", "c1", run, BEAT, _error, "event: done\ndata: stopped\n\n")
        await asyncio.sleep(0.1)
        assert await Turns.stop_now("u1", "c1")
        turn = await Turns.turn_now("u1", "c1")
        assert turn is not None
        frames = await asyncio.wait_for(_collect(turn), timeout=5)
        assert frames[-1] == "event: done\ndata: stopped\n\n"
        assert not await Turns.stop_now("u1", "c1")
        assert await Turns.turn_now("u2", "c1") is None

    asyncio.run(go())


def test_a_turn_whose_worker_died_ends_once_with_its_failure_frame(monkeypatch: Any) -> None:
    server = _Valkey()
    monkeypatch.setattr(Turns, "_valkey", lambda: server)
    stage = 'event: stage\ndata: {"stage": "generating"}\n\n'
    lost = _error(Turns.TurnLostError())
    # What a worker that died mid-turn leaves: a running turn, its last beat long ago, its failure frame made ahead.
    server.values["rpgai:turn:u1:c1"] = "t1"
    server.hashes["rpgai:turn-by-id:t1"] = {
        "id": "t1",
        "chat_id": "c1",
        "stage": "generating",
        "started_at": "1",
        "done": "0",
        "beat": "1",
        "lost": lost,
    }
    server.lists["rpgai:turn-frames:t1"] = [stage]

    async def go() -> None:
        ended = await Turns.turn_now("u1", "c1")
        assert ended is not None and ended.done
        assert await asyncio.wait_for(_collect(ended), timeout=5) == [stage, lost]
        again = await Turns.turn_now("u1", "c1")
        assert again is not None and await _collect(again) == [stage, lost]

        async def run() -> AsyncIterator[str]:
            async def pieces() -> AsyncIterator[str]:
                yield "event: token\ndata: next\n\n"

            return pieces()

        # The chat isn't held: the person's next turn starts.
        assert await Turns.begin_turn("u1", "c1", run, BEAT, _error, "stopped") is not None

    asyncio.run(go())


def test_a_quiet_turn_keeps_beating_while_its_worker_lives(monkeypatch: Any) -> None:
    server = _Valkey()
    monkeypatch.setattr(Turns, "_valkey", lambda: server)
    monkeypatch.setattr(Turns, "BEAT_SECONDS", 0.0)

    async def go() -> None:
        async def run() -> AsyncIterator[str]:
            async def pieces() -> AsyncIterator[str]:
                await asyncio.sleep(1.5)
                yield "event: token\ndata: late\n\n"

            return pieces()

        started = await Turns.begin_turn("u1", "c1", run, BEAT, _error, "stopped")
        assert started is not None
        server.hashes[f"rpgai:turn-by-id:{started.id}"]["beat"] = "0"
        await asyncio.sleep(1.2)
        alive = await Turns.turn_now("u1", "c1")
        assert alive is not None and not alive.done
        frames = await asyncio.wait_for(_collect(alive), timeout=5)
        assert [piece for piece in frames if piece != BEAT] == ["event: token\ndata: late\n\n"]

    asyncio.run(go())
