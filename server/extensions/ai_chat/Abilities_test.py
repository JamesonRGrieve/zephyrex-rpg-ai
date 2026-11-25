# SPDX-License-Identifier: AGPL-3.0-or-later
"""A plain ability never holds the event loop (CT 7103, 2026-11-25 06:56:41-06:57:28Z: one worker answered nothing for
47 s while a turn ran, and a campaign start queued behind it timed out)."""

from __future__ import annotations

import asyncio
import time

from zephyrex.extensions.ai_chat.Abilities import call_ability  # type: ignore[import-not-found]


def test_a_slow_plain_ability_leaves_the_loop_free() -> None:
    def slow(seconds: float) -> str:
        time.sleep(seconds)
        return "done"

    async def both() -> tuple[str, float]:
        began = time.monotonic()
        first: list[float] = []

        async def ticking() -> None:
            await asyncio.sleep(0.05)
            first.append(time.monotonic() - began)

        answer, _ = await asyncio.gather(call_ability(slow, 0.6), ticking())
        return answer, first[0]

    answer, first_tick = asyncio.run(both())
    # Held on the loop, the ticker's first tick lands only after the 0.6 s ability returns; free, at about 0.05 s.
    assert answer == "done" and first_tick < 0.3


def test_an_async_ability_is_awaited_on_the_loop() -> None:
    async def quick(value: int) -> int:
        return value + 1

    assert asyncio.run(call_ability(quick, 1)) == 2


def test_a_plain_ability_handing_back_an_awaitable_is_awaited() -> None:
    async def later() -> str:
        return "later"

    assert asyncio.run(call_ability(lambda: later())) == "later"
