# SPDX-License-Identifier: AGPL-3.0-or-later
"""An ability called from async code without holding the event loop (the operator, 2026-11-25: "Is server framework
not fully multithreaded? This sounds like a terrible fucking extension design"). The wiki's and the VTT's abilities are
mostly plain functions doing database work; called inline from a route, each held the one worker's loop, and every
other request waited (CT 7103, 06:56:41-06:57:28Z: a campaign start queued behind a turn and timed out)."""

from __future__ import annotations

import asyncio
import inspect
from typing import Any


async def call_ability(ability: Any, *args: Any, **kwargs: Any) -> Any:
    """The ability's answer: a coroutine function awaited on the loop, a plain function run in a worker thread (its
    answer awaited if it hands back an awaitable)."""
    call = ability.__call__ if callable(ability) and not inspect.isfunction(ability) else None
    if inspect.iscoroutinefunction(ability) or (call is not None and inspect.iscoroutinefunction(call)):
        return await ability(*args, **kwargs)
    answer = await asyncio.to_thread(ability, *args, **kwargs)
    return await answer if inspect.isawaitable(answer) else answer
