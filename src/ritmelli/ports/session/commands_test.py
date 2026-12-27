import asyncio
from copy import deepcopy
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
from ritmelli.ports.session.commands import Broken, Clogged, Commands

ALLOWED = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
DONE: dict[str, Any] = {"ok": True, "rev": 9000, "data": {}, "later": 1}
FOLDER = "C:\\Users\\someone\\Music"
FAILED: Any = (OSError(FOLDER), ServerDisconnectedError(FOLDER), Exception(FOLDER), {})
TEXTS = ("", "now", " três É ", "três É\n" * 144)
VALUES: Any = (None, False, True, 0, 0.43, 9000, -2 / 3, *TEXTS, [{}, 1], {"a": []})
FOUND = {"outcome": "playing_now", "title": "Three", "position": None}


def error(key: str, **params: str) -> dict[str, Any]:
    return {"error": {"key": key, "params": params}}


AWAY = error("session.app_away")
ASKED: Any = (
    ("request", {}, error("kernel.bad_argument")),
    ("request", {"text": "three"}, {"data": FOUND}),
    ("skip", {}, error("kernel.effect_failed")),
    ("skip", {}, error("queue.play_failed", title=" Two\nÉ ")),
    ("skip", {}, error("queue.play_failed", title="")),
    ("skip", {}, error("queue.audio_missing", title="goNe" * 251)),
    ("skip", {}, error("queue.empty")),
    ("volume", {"level": 1 / 3}, {"data": {"level": 1 / 3}}),
    ("pause", {}, {"data": None}),
    ("duck", {"db": 6.0, "ms": 2000}, {"data": {"duck": {"db": 6.0, "ms": 2000}}}),
    ("volume", {}, error("volume.needs_level_or_step")),
)


@pytest.fixture
def heard(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """What can come from the app, next to the part of it that may go out."""
    monkeypatch.setattr("ritmelli.sources.mock.Resolved", Mock(side_effect=FAILED[0]))
    refs = ("mock:one", "mock:refuse", "mock:refuse", "shelf:mock:missing")
    titles = ("One", " Two\nÉ ", "", "goNe" * 251)
    queue = QueueState(tuple(map(Entry, "abcd", refs, titles)))
    run = executors("mock", EFFECT_PACKAGES)
    keeper = started(request, Keeper(REGISTRY, run, State().put(queue)))
    real: list[Any] = []
    for name, args, part in ASKED:
        monkeypatch.setattr(REGISTRY.commands[name], "EXAMPLE", args)
        answer = sent(keeper, name, [(Role.REMOTE, "")])[0][1]
        real.append((answer | {"rev": 9 * answer["rev"]}, part))
    full = {"title": "goNe" * 251} | {str(v): v for v in VALUES}
    own = [(DONE | {"data": deepcopy(d)}, {"data": d}) for d in ({}, full)]
    return [*real, *own, *((e, AWAY) for e in (*FAILED, Exception(), TimeoutError()))]


def reply(id_: str, rev: int, part: dict[str, Any]) -> dict[str, Any]:
    return {"type": "reply", "id": id_, "ok": "data" in part, "rev": rev, **part}


async def taken(post: Mock, say: AsyncMock, *commands: tuple[str, str]) -> None:
    child = Commands(post, say, lambda: 7, lambda _: True)
    child.allow({name for _, name in commands if name != "stop"})
    for id_, name in commands:
        child.take({"id": id_, "name": name, "args": {}})


def test_only_the_key_and_the_title_of_an_error_go_out_and_a_failure_is_recorded(
    heard: list[Any], recorded: list[dict[str, Any]]
) -> None:
    assert str(heard).count("someone") == 5
    post, say = AsyncMock(side_effect=[answer for answer, _ in heard]), AsyncMock()
    names = ("duck pause volume request skip".split() * 4)[: len(heard)]
    asyncio.run(taken(post, say, *((f"a{n}", name) for n, name in enumerate(names))))
    assert [call.args[0] for call in say.call_args_list] == [
        reply(f"a{n}", 7 if part == AWAY else answer["rev"], part)
        for n, (answer, part) in enumerate(heard)
    ]
    assert [each["where"] for each in recorded] == names[-6:]
    assert [each["opens"] for each in recorded] == [*[False] * 2, *[True] * 3, False]


def test_an_id_has_1_to_64_letters_digits_underscores_and_hyphens() -> None:
    post, say = AsyncMock(return_value=DONE), AsyncMock()
    bad = [c + b for b in ("", "b") for c in map(chr, range(256)) if c not in ALLOWED]
    for id_ in ("", "a" * 65, "../a1", *(a + b for a in ("", "a", "a1") for b in bad)):
        with pytest.raises(Broken):
            asyncio.run(taken(post, say, (id_, "skip")))
    ids = [*ALLOWED, ALLOWED]
    asyncio.run(taken(post, say, *((id_, "skip") for id_ in ids)))
    assert [call.args[2] for call in post.call_args_list] == ids
    assert [call.args[0]["id"] for call in say.call_args_list] == ids


def test_4_requests_and_8_other_commands_run_at_once() -> None:
    post = Mock(side_effect=[asyncio.Event().wait() for _ in range(12)])
    commands = [(f"a{n}", "request" if n < 5 else "skip") for n in range(14)]
    asyncio.run(taken(post, AsyncMock(), *commands))
    assert [call.args[0] for call in post.mock_calls] == ["request"] * 4 + ["skip"] * 8


def test_the_last_500_that_ran_and_the_last_500_refused_are_kept() -> None:
    done = AsyncMock(return_value=DONE)
    post = Mock(side_effect=[asyncio.sleep(9), *(done() for _ in range(503))])
    ran = [("held", "skip"), *((f"ran{n}", "skip") for n in range(501))]
    refused = [(f"no{n}", "stop") for n in range(501)]
    again = [(id_, "skip") for id_ in ("held", "ran1", "no1", "ran0", "no0")]
    asyncio.run(taken(post, AsyncMock(), *ran, *again[:2], *refused, *again))
    assert [call.args[2] for call in post.call_args_list[502:]] == ["ran0", "no0"]


def test_the_command_after_100_replies_that_wait_drops_the_link(
    recorded: list[dict[str, Any]],
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """A reply that fails does not count. This code neither records nor logs its error:
    only asyncio tells it, and this test leaves that out."""
    post = AsyncMock(return_value=DONE)
    held = [asyncio.Event().wait() for _ in range(100)]
    say: Any = Mock(side_effect=[OSError(FOLDER), *held])
    commands = [*((f"a{n}", "skip") for n in range(101)), ("a101", "stop")]

    async def scenario() -> None:
        asyncio.get_running_loop().set_exception_handler(lambda _loop, _told: None)
        await taken(post, say, *commands)

    with pytest.raises(ConnectionError) as raised:
        asyncio.run(scenario())
    assert (raised.type, raised.value.args, post.call_count) == (Clogged, (), 101)
    assert (recorded, caplog.text, *capfd.readouterr()) == ([], "", "", "")
