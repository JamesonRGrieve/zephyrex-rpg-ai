# SPDX-License-Identifier: AGPL-3.0-or-later
"""Each test starts with the wiki reads' caches empty (WikiReads: the world, the turn, the lore, the known names, the
matching and the built contexts), so one test's stubbed answers are never another's (build94's gate: NamingFor_test
read a known-names answer cached by an earlier test, its stub at a reused address)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def _fresh_wiki_reads() -> Iterator[None]:
    def clear() -> None:
        try:
            from zephyrex.extensions.ai_chat import WikiReads  # type: ignore[import-not-found]
        except ImportError:
            return
        WikiReads._clear_local()
        WikiReads._WORLD.clear()
        WikiReads._WORLD_READ.clear()
        WikiReads._SHARED_BIN[0] = None

    clear()
    yield
    clear()
