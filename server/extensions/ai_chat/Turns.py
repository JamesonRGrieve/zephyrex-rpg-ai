# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fully asynchronous turns (the operator, 2026-11-23: "Send makes two requests. One posts the turn and
returns at once; the server processes it entirely on its own. The other subscribes to its stream;
dropping that subscription has no effect on the server's work, and on reconnecting the result is
there. Stop is its own request that interrupts the server.").

A turn is the reply's stream run as a server task whose frames are kept in order: a subscriber reads
them from any index (from 0 on reconnecting, so it gets the whole reply) and then follows live; one
that drops changes nothing. A finished turn is kept for ``KEEP_SECONDS`` so a late reconnect still
finds it. One turn at a time per person and chat.

Shared across workers when VALKEY_URI is set (the operator, 2026-12-01: the server runs several workers on dev's 8
cores): the turn's state is a Valkey hash, its frames a list, a channel wakes its followers and another stops it, so
the worker that runs a turn and the one a person's next request lands on needn't be the same. Without VALKEY_URI (one
worker, the tests) it stays in this process. The routes use the async begin_turn, turn_now and stop_now.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any, ClassVar

#: How long a finished turn's frames stay for a reconnect.
KEEP_SECONDS = 900.0


class Turn:
    """One turn's frames, in order, and whether it has finished."""

    def __init__(self, chat_id: str) -> None:
        self.id = str(uuid.uuid4())
        self.chat_id = chat_id
        self.frames: list[str] = []
        self.done = False
        self.finished_at: float | None = None
        self.task: asyncio.Task[Any] | None = None
        self._changed = asyncio.Event()
        #: Where the turn is (the operator, 2026-11-24: the page asks whether processing is in progress, so Stop
        #: never disappears mid generation or while waiting for formatting): generating, formatting, saving.
        self.stage = "generating"
        self.started_at = time.time()

    def add(self, piece: str) -> None:
        if piece.startswith("event: stage\n"):
            # A stage frame says where the turn has got to; it's kept, as every frame is.
            try:
                self.stage = str(json.loads(piece.split("data: ", 1)[1].strip()).get("stage") or self.stage)
            except (IndexError, ValueError, AttributeError):
                pass
        self.frames.append(piece)
        self._wake()

    def finish(self) -> None:
        self.done = True
        self.finished_at = time.monotonic()
        self._wake()

    def _wake(self) -> None:
        changed, self._changed = self._changed, asyncio.Event()
        changed.set()

    async def follow(self, start: int, heartbeat: str, interval: float) -> AsyncIterator[str]:
        """The frames from ``start``, then each as it comes, a heartbeat in any pause, until the turn ends."""
        index = max(0, start)
        while True:
            while index < len(self.frames):
                yield self.frames[index]
                index += 1
            if self.done:
                return
            changed = self._changed
            try:
                await asyncio.wait_for(changed.wait(), timeout=interval)
            except TimeoutError:
                yield heartbeat


_TURNS: dict[tuple[str, str], Turn] = {}


def _forget_old() -> None:
    now = time.monotonic()
    for key, turn in list(_TURNS.items()):
        if turn.done and turn.finished_at is not None and now - turn.finished_at > KEEP_SECONDS:
            del _TURNS[key]


def turn_of(requester_id: str, chat_id: str) -> Turn | None:
    """The person's turn on a chat, running or finished (until it's forgotten), or None."""
    _forget_old()
    return _TURNS.get((requester_id, chat_id))


def start_turn(
    requester_id: str,
    chat_id: str,
    run: Callable[[], Awaitable[AsyncIterator[str]]],
    heartbeat: str,
    on_error: Callable[[BaseException], str],
    on_stop: str,
) -> Turn | None:
    """A turn begun as a server task, its frames kept (heartbeats aren't); None while another runs."""
    running = turn_of(requester_id, chat_id)
    if running is not None and not running.done:
        return None
    turn = Turn(chat_id)
    _TURNS[(requester_id, chat_id)] = turn

    async def body() -> None:
        pieces: AsyncIterator[str] | None = None
        try:
            pieces = await run()
            async for piece in pieces:
                if piece != heartbeat:
                    turn.add(piece)
        except asyncio.CancelledError:
            turn.add(on_stop)
        except Exception as error:  # a failed turn says so to its subscribers, then ends
            turn.add(on_error(error))
        finally:
            closing = getattr(pieces, "aclose", None)
            if closing is not None:
                try:
                    await closing()
                except Exception:  # the stream's own cleanup (the upstream client) never stops the end
                    pass
            turn.finish()

    turn.task = asyncio.ensure_future(body())
    return turn


def stop_turn(requester_id: str, chat_id: str) -> bool:
    """The person's running turn on a chat interrupted on the server; False when none runs."""
    turn = turn_of(requester_id, chat_id)
    if turn is None or turn.done or turn.task is None:
        return False
    turn.task.cancel()
    return True


# ---- shared across workers (Valkey) ---------------------------------------------------------------------------------

#: How long a running turn's keys live before they're taken as abandoned (a worker that died mid-turn).
RUNNING_SECONDS = 6 * 3600.0
#: A running turn whose worker hasn't beaten for this long is taken as abandoned (the worker died: build94's suite,
#: 2026-12-03, a worker re-spawned mid-turn left the page on "Narrator is writing…" for good), so the chat isn't held.
SILENT_SECONDS = 120.0
#: How often the worker running a turn says it's alive, frames or not (a story queued on a busy tier writes none).
BEAT_SECONDS = 15.0


class TurnLostError(Exception):
    """The worker running a turn stopped before it finished."""

    detail: ClassVar[dict[str, str]] = {"message": "The server lost this reply before it finished. Send it again."}


_CLIENT: Any = None
#: The running turns' stop listeners, held so none is collected while it listens.
_LISTENERS: set[asyncio.Future[Any]] = set()


def _valkey() -> Any:
    """This worker's Valkey client, or None without VALKEY_URI (made in the worker, after the fork)."""
    global _CLIENT
    uri = os.environ.get("VALKEY_URI", "").strip()
    if not uri:
        return None
    if _CLIENT is None:
        from redis import asyncio as redis_asyncio  # type: ignore[import-not-found,unused-ignore]

        _CLIENT = redis_asyncio.from_url(uri, decode_responses=True)
    return _CLIENT


def _state_key(requester_id: str, chat_id: str) -> str:
    return f"rpgai:turn:{requester_id}:{chat_id}"


def _frames_key(turn_id: str) -> str:
    return f"rpgai:turn-frames:{turn_id}"


def _wake_channel(turn_id: str) -> str:
    return f"rpgai:turn-wake:{turn_id}"


def _stop_channel(turn_id: str) -> str:
    return f"rpgai:turn-stop:{turn_id}"


class SharedTurn:
    """A turn as Valkey holds it, read by any worker: what turn_of's Turn offers (id, done, stage, started_at,
    follow)."""

    def __init__(self, client: Any, state: dict[str, str]) -> None:
        self.client = client
        self.id = state.get("id", "")
        self.chat_id = state.get("chat_id", "")
        self.stage = state.get("stage", "generating")
        self.started_at = float(state.get("started_at") or 0.0)
        self.done = state.get("done") == "1"

    async def follow(self, start: int, heartbeat: str, interval: float) -> AsyncIterator[str]:
        """The frames from ``start``, then each as it comes, a heartbeat in any pause, until the turn ends."""
        index = max(0, start)
        listening = self.client.pubsub()
        # Listening before reading, so a frame added between the read and the wait still wakes it.
        await listening.subscribe(_wake_channel(self.id))
        try:
            while True:
                for piece in await self.client.lrange(_frames_key(self.id), index, -1):
                    yield piece
                    index += 1
                state = await self.client.hgetall(f"rpgai:turn-by-id:{self.id}") or {}
                if state.get("done") == "1":
                    for piece in await self.client.lrange(_frames_key(self.id), index, -1):
                        yield piece
                        index += 1
                    return
                woken = await listening.get_message(ignore_subscribe_messages=True, timeout=interval)
                if woken is None:
                    yield heartbeat
        finally:
            try:
                await listening.unsubscribe(_wake_channel(self.id))
                await listening.aclose()
            except Exception:  # a closed connection's cleanup never ends the follow badly
                pass


async def turn_now(requester_id: str, chat_id: str) -> Turn | SharedTurn | None:
    """The person's turn on a chat, running or finished (until it's forgotten), from whichever worker ran it."""
    client = _valkey()
    if client is None:
        return turn_of(requester_id, chat_id)
    turn_id = await client.get(_state_key(requester_id, chat_id))
    if not turn_id:
        return None
    state = await client.hgetall(f"rpgai:turn-by-id:{turn_id}") or {}
    if not state:
        return None
    if state.get("done") != "1" and time.time() - float(state.get("beat") or 0.0) > SILENT_SECONDS:
        # Its worker died mid-turn: ended with the turn's own failure frame, so the page says so and the chat isn't
        # held. Only the first to see it ends it (hsetnx on "lost_at"), so the frame goes in once.
        by_id = f"rpgai:turn-by-id:{turn_id}"
        if await client.hsetnx(by_id, "lost_at", str(time.time())):
            if state.get("lost"):
                await client.rpush(_frames_key(turn_id), state["lost"])
            await client.hset(by_id, mapping={"done": "1", "finished_at": str(time.time())})
            for key in (by_id, _frames_key(turn_id), _state_key(requester_id, chat_id)):
                await client.expire(key, int(KEEP_SECONDS))
            await client.publish(_wake_channel(turn_id), "1")
        state["done"] = "1"
    return SharedTurn(client, state)


async def begin_turn(
    requester_id: str,
    chat_id: str,
    run: Callable[[], Awaitable[AsyncIterator[str]]],
    heartbeat: str,
    on_error: Callable[[BaseException], str],
    on_stop: str,
) -> Turn | SharedTurn | None:
    """start_turn, shared across workers when Valkey is set; None while another of the person's turns runs."""
    client = _valkey()
    if client is None:
        return start_turn(requester_id, chat_id, run, heartbeat, on_error, on_stop)
    claim = f"rpgai:turn-claim:{requester_id}:{chat_id}"
    if not await client.set(claim, "1", nx=True, ex=10):
        return None
    try:
        running = await turn_now(requester_id, chat_id)
        if running is not None and not running.done:
            return None
        turn_id = str(uuid.uuid4())
        by_id = f"rpgai:turn-by-id:{turn_id}"
        now = time.time()
        state = {"id": turn_id, "chat_id": chat_id, "stage": "generating", "started_at": str(now), "done": "0"}
        await client.hset(by_id, mapping={**state, "beat": str(now), "lost": on_error(TurnLostError())})
        await client.expire(by_id, int(RUNNING_SECONDS))
        await client.set(_state_key(requester_id, chat_id), turn_id, ex=int(RUNNING_SECONDS))
    finally:
        await client.delete(claim)

    async def add(piece: str) -> None:
        fields = {"beat": str(time.time())}
        if piece.startswith("event: stage\n"):
            try:
                fields["stage"] = str(json.loads(piece.split("data: ", 1)[1].strip()).get("stage") or "generating")
            except (IndexError, ValueError, AttributeError):
                pass
        await client.rpush(_frames_key(turn_id), piece)
        await client.expire(_frames_key(turn_id), int(RUNNING_SECONDS))
        await client.hset(by_id, mapping=fields)
        await client.publish(_wake_channel(turn_id), "1")

    async def body() -> None:
        pieces: AsyncIterator[str] | None = None
        try:
            pieces = await run()
            async for piece in pieces:
                if piece != heartbeat:
                    await add(piece)
        except asyncio.CancelledError:
            await add(on_stop)
        except Exception as error:  # a failed turn says so to its followers, then ends
            await add(on_error(error))
        finally:
            closing = getattr(pieces, "aclose", None)
            if closing is not None:
                try:
                    await closing()
                except Exception:  # the stream's own cleanup (the upstream client) never stops the end
                    pass
            await client.hset(by_id, mapping={"done": "1", "finished_at": str(time.time())})
            for key in (by_id, _frames_key(turn_id), _state_key(requester_id, chat_id)):
                await client.expire(key, int(KEEP_SECONDS))
            await client.publish(_wake_channel(turn_id), "1")

    task = asyncio.ensure_future(body())

    async def stopper() -> None:
        # Stop is asked of any worker; this one, which runs the turn, listens for it.
        listening = client.pubsub()
        await listening.subscribe(_stop_channel(turn_id))
        beat = time.monotonic()
        try:
            while not task.done():
                asked = await listening.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if asked is not None:
                    task.cancel()
                    return
                if time.monotonic() - beat >= BEAT_SECONDS and not task.done():
                    # Alive, frames or not: SILENT_SECONDS without this means the worker died.
                    beat = time.monotonic()
                    await client.hset(by_id, mapping={"beat": str(time.time())})
        finally:
            try:
                await listening.unsubscribe(_stop_channel(turn_id))
                await listening.aclose()
            except Exception:
                pass

    listener = asyncio.ensure_future(stopper())
    _LISTENERS.add(listener)
    listener.add_done_callback(_LISTENERS.discard)
    return SharedTurn(client, state)


async def stop_now(requester_id: str, chat_id: str) -> bool:
    """stop_turn, shared across workers when Valkey is set: the running turn's worker is told to interrupt it."""
    client = _valkey()
    if client is None:
        return stop_turn(requester_id, chat_id)
    turn = await turn_now(requester_id, chat_id)
    if turn is None or turn.done:
        return False
    return bool(await client.publish(_stop_channel(turn.id), "1"))
