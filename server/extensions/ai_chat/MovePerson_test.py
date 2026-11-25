# SPDX-License-Identifier: AGPL-3.0-or-later
"""A move with the VTT loaded is the VTT's (WikiReads.move_person; VTT's map testing plan, 2026-11-25): its refusal is a
refusal, never the wiki's move, which changed the place while the token stayed (the operator: "Maps are still
completely fucked"). Without the VTT, the wiki's move stands."""

import asyncio
from typing import Any
from unittest.mock import patch

from fastapi import HTTPException

from zephyrex.extensions.ai_chat import WikiReads  # type: ignore[import-not-found]


def _move(pilot: Any, wiki_move: Any) -> bool:
    abilities = {"pilot_token": pilot, "move_person": wiki_move}
    with patch.object(WikiReads, "loaded_ability", lambda _registry, _ext, name: abilities.get(name)):
        return asyncio.run(WikiReads.move_person(object(), "u1", "p1", "loc1", "walked in"))


def test_a_refused_vtt_move_is_refused_and_the_wiki_never_moves_them() -> None:
    wiki_calls: list[Any] = []

    def refused(*_args: Any, **_kwargs: Any) -> Any:
        raise HTTPException(status_code=409, detail={"message": "no map there"})

    assert _move(refused, lambda *args, **kwargs: wiki_calls.append(args) or {"id": "p1"}) is False
    assert wiki_calls == []


def test_a_vtt_move_that_lands_is_a_move() -> None:
    assert _move(lambda *_args, **_kwargs: {"token": "t1"}, lambda *_args, **_kwargs: None) is True


def test_without_the_vtt_the_wikis_move_stands() -> None:
    assert _move(None, lambda *_args, **_kwargs: {"id": "p1"}) is True
