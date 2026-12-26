import asyncio
import string
from collections import Counter
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from aiohttp import ServerDisconnectedError

from ritmelli.features.conformance_test import REGISTRY, sent
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.ports.session.commands import Commands

ALLOWED = string.ascii_letters + string.digits + "_-"
DONE = {"ok": True, "rev": 9, "data": None}
FOLDER = "C:\\Users\\someone\\Music"
FAILURES: tuple[Any, ...] = (OSError(FOLDER), ServerDisconnectedError(FOLDER), {})


def error(key: str, **params: str) -> dict[str, Any]:
    return {"error": {"key": key, "params": params}}


AWAY = error("session.app_away")
ASKED = (
    ("skip", error("kernel.effect_failed")),
    ("skip", error("queue.play_failed", title="Two")),
    ("skip", error("queue.play_failed", title="")),
    ("skip", error("queue.empty")),
    ("request", error("kernel.bad_argument")),
    ("volume", {"data": {"level": 0.6 / 1.4}}),
    ("pause", {"data": None}),
)


@pytest.fixture
def heard(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """What the real app answers to a session for each of ASKED, and each failure to
    answer, next to the part of it that may go out."""
    breaks = Mock(side_effect=OSError(FOLDER))
    monkeypatch.setattr("ritmelli.sources.mock.Resolved", breaks)
    monkeypatch.setattr(REGISTRY.commands["request"], "EXAMPLE", None)
    tracks = (("mock:one", "One"), ("mock:refuse", "Two"), ("mock:refuse", ""))
    queue = QueueState(tuple(Entry(title, ref, title) for ref, title in tracks))
    run = executors("mock", EFFECT_PACKAGES)
    keeper = started(request, Keeper(REGISTRY, run, State().put(queue)))
    asked = [(Role.REMOTE, "")]
    answers = [(sent(keeper, name, asked)[0][1], part) for name, part in ASKED]
    return [*answers, *((failure, AWAY) for failure in FAILURES)]


def reply(id_: str, rev: int, part: dict[str, Any]) -> dict[str, Any]:
    return {"type": "reply", "id": id_, "ok": "data" in part, "rev": rev, **part}


def take(post: AsyncMock, say: AsyncMock, *commands: tuple[str, str]) -> None:
    """Takes each id and name in one turn of the loop, as when they come together."""

    async def taken() -> None:
        child = Commands(post, say, lambda: 7, lambda _: True)
        child.allow(["request", "skip"])
        for id_, name in commands:
            child.take({"id": id_, "name": name, "args": {}})

    asyncio.run(taken())


def test_only_the_key_and_the_title_of_an_error_go_out_and_a_failure_is_recorded(
    heard: list[Any], recorded: list[dict[str, Any]]
) -> None:
    assert str(heard).count("someone") == 4
    post, say = AsyncMock(side_effect=[answer for answer, _ in heard]), AsyncMock()
    take(post, say, *((f"a{n}", "skip") for n in range(len(heard))))
    assert [call.args[0] for call in say.call_args_list] == [
        reply(f"a{n}", 7 if part == AWAY else answer["rev"], part)
        for n, (answer, part) in enumerate(heard)
    ]
    told = [(each["where"], each["opens"]) for each in recorded]
    assert told == [("skip", False), ("skip", False), ("skip", True)]


def test_an_id_has_1_to_64_letters_digits_underscores_and_hyphens() -> None:
    post = AsyncMock(return_value=DONE)
    others = [each for each in map(chr, range(256)) if each not in ALLOWED]
    for id_ in ("", "a" * 65, *others, *(f"a{each}" for each in others)):
        with pytest.raises(ValueError):
            take(post, AsyncMock(), (id_, "skip"))
    take(post, AsyncMock(), *((id_, "skip") for id_ in (*ALLOWED, ALLOWED)))
    assert post.call_count == 65


def test_4_requests_and_8_other_commands_run_at_once() -> None:
    async def held(*_: object) -> None:
        await asyncio.Event().wait()

    post = AsyncMock(side_effect=held)
    names = [*["request"] * 5, *["skip"] * 9]
    take(post, AsyncMock(), *((f"a{n}", name) for n, name in enumerate(names)))
    ran = Counter(call.args[0] for call in post.call_args_list)
    assert ran == {"request": 4, "skip": 8}


def test_the_last_500_that_ran_and_the_last_500_refused_are_kept() -> None:
    post = AsyncMock(return_value=DONE)
    ran = [(f"ran{n}", "skip") for n in range(501)]
    refused = [(f"no{n}", "stop") for n in range(501)]
    again = [("ran1", "skip"), ("no1", "skip"), ("ran0", "skip"), ("no0", "skip")]
    take(post, AsyncMock(), *ran, *refused, *again)
    assert [call.args[2] for call in post.call_args_list[501:]] == ["ran0", "no0"]
