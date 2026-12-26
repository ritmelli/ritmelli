import asyncio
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

ALLOWED = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
DONE: dict[str, Any] = {"ok": True, "rev": 0, "data": {}, "later": 1}
FOLDER = "C:\\Users\\someone\\Music"
FAILED: Any = (OSError(FOLDER), ServerDisconnectedError(FOLDER), Exception(FOLDER), {})
TEXTS = ("", " três É ", "três É\n" * 144)
VALUES: Any = (None, False, True, 0, 0.43, 9000, -2 / 3, *TEXTS, [{}, 1], {"a": []})
EACH = dict(zip("abcdefghijkl", VALUES, strict=True))
FOUND = {"outcome": "playing_now", "title": "Three", "position": None}


def error(key: str, **params: str) -> dict[str, Any]:
    return {"error": {"key": key, "params": params}}


AWAY = error("session.app_away")
ASKED: Any = (
    ("request", {"text": "three"}, {"data": FOUND}),
    ("skip", {}, error("kernel.effect_failed")),
    ("skip", {}, error("queue.play_failed", title=" Two É ")),
    ("skip", {}, error("queue.play_failed", title="")),
    ("skip", {}, error("queue.audio_missing", title="goNe\n" * 201)),
    ("skip", {}, error("queue.empty")),
    ("request", {}, error("kernel.bad_argument")),
    ("volume", {"level": 1 / 3}, {"data": {"level": 1 / 3}}),
    ("pause", {}, {"data": None}),
    ("duck", {"db": 6.0, "ms": 2000}, {"data": {"duck": {"db": 6.0, "ms": 2000}}}),
    ("volume", {}, error("volume.needs_level_or_step")),
)


@pytest.fixture
def heard(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """What the real app answers to a session for each of ASKED, one answer with empty
    data, one with EACH and each failure to answer, next to the part that may go out."""
    monkeypatch.setattr("ritmelli.sources.mock.Resolved", Mock(side_effect=FAILED[0]))
    refs = ("mock:one", "mock:refuse", "mock:refuse", "shelf:mock:missing")
    titles = ("One", " Two É ", "", "goNe\n" * 201)
    queue = QueueState(tuple(map(Entry, "abcd", refs, titles)))
    run = executors("mock", EFFECT_PACKAGES)
    keeper = started(request, Keeper(REGISTRY, run, State().put(queue)))
    answers: list[Any] = []
    for name, args, part in ASKED:
        monkeypatch.setattr(REGISTRY.commands[name], "EXAMPLE", args)
        answers.append((sent(keeper, name, [(Role.REMOTE, "")])[0][1], part))
    done = [(DONE | {"data": each}, {"data": each}) for each in ({}, EACH)]
    return [*answers, *done, *((each, AWAY) for each in FAILED)]


def reply(id_: str, rev: int, part: dict[str, Any]) -> dict[str, Any]:
    return {"type": "reply", "id": id_, "ok": "data" in part, "rev": rev, **part}


async def taken(post: Mock, say: AsyncMock, *commands: tuple[str, str]) -> None:
    """Takes each id and name in one turn of the loop, as when they come together."""
    child = Commands(post, say, lambda: 7, lambda _: True)
    child.allow(["request", "skip"])
    for id_, name in commands:
        child.take({"id": id_, "name": name, "args": {}})


def test_only_the_key_and_the_title_of_an_error_go_out_and_a_failure_is_recorded(
    heard: list[Any], recorded: list[dict[str, Any]]
) -> None:
    assert str(heard).count("someone") == 5
    post, say = AsyncMock(side_effect=[answer for answer, _ in heard]), AsyncMock()
    commands = [(f"a{n}", ("request", "skip")[n % 2]) for n in range(len(heard))]
    asyncio.run(taken(post, say, *commands))
    assert [call.args[0] for call in say.call_args_list] == [
        reply(f"a{n}", 7 if part == AWAY else answer["rev"], part)
        for n, (answer, part) in enumerate(heard)
    ]
    assert [each["where"] for each in recorded] == ["skip", "request"] * 2
    assert [each["opens"] for each in recorded] == [False, False, True, True]


def test_an_id_has_1_to_64_letters_digits_underscores_and_hyphens() -> None:
    post = AsyncMock(return_value=DONE)
    others = [each for each in map(chr, range(256)) if each not in ALLOWED]
    for id_ in ("", "a" * 65, *others, *(f"a{each}" for each in others)):
        with pytest.raises(ValueError):
            asyncio.run(taken(post, AsyncMock(), (id_, "skip")))
    ids = [*ALLOWED, ALLOWED]
    asyncio.run(taken(post, AsyncMock(), *((id_, "skip") for id_ in ids)))
    assert [call.args[2] for call in post.call_args_list] == ids


def test_4_requests_and_8_other_commands_run_at_once() -> None:
    post = Mock(side_effect=[asyncio.Event().wait() for _ in range(12)])
    commands = [(f"a{n}", "request" if n < 5 else "skip") for n in range(14)]
    asyncio.run(taken(post, AsyncMock(), *commands))
    ran = [call.args[0] for call in post.call_args_list]
    assert ran == [*["request"] * 4, *["skip"] * 8]


def test_the_last_500_that_ran_and_the_last_500_refused_are_kept() -> None:
    post = AsyncMock(return_value=DONE)
    ran = [(f"ran{n}", "skip") for n in range(501)]
    refused = [(f"no{n}", "stop") for n in range(501)]
    again = [("ran1", "skip"), ("no1", "skip"), ("ran0", "skip"), ("no0", "skip")]
    asyncio.run(taken(post, AsyncMock(), *ran, again[0], *refused, *again))
    assert [call.args[2] for call in post.call_args_list[501:]] == ["ran0", "no0"]
