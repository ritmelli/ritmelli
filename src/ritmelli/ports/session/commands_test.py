import asyncio
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from aiohttp import ClientConnectionResetError, ServerDisconnectedError

from ritmelli.features.conformance_test import REGISTRY, sent
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.ports.session.commands import Clogged, Commands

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
    ("request", {"text": "three"}, {"data": FOUND}),
    ("skip", {}, error("kernel.effect_failed")),
    ("skip", {}, error("queue.play_failed", title=" Two\nÉ ")),
    ("skip", {}, error("queue.play_failed", title="")),
    ("skip", {}, error("queue.audio_missing", title="goNe" * 251)),
    ("skip", {}, error("queue.empty")),
    ("request", {}, error("kernel.bad_argument")),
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
    own = [(DONE | {"data": d}, {"data": d}) for d in ({}, {str(v): v for v in VALUES})]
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
    commands = [(f"a{n}", name) for n, name in enumerate(names)]
    asyncio.run(taken(post, say, *commands))
    assert [call.args[0] for call in say.call_args_list] == [
        reply(f"a{n}", 7 if part == AWAY else answer["rev"], part)
        for n, (answer, part) in enumerate(heard)
    ]
    assert [each["where"] for each in recorded] == names[-6:]
    assert [each["opens"] for each in recorded] == [*[False] * 2, *[True] * 3, False]


def test_an_id_has_1_to_64_letters_digits_underscores_and_hyphens() -> None:
    post, say = AsyncMock(return_value=DONE), AsyncMock()
    bad = [each for each in map(chr, range(256)) if each not in ALLOWED]
    for id_ in ("", "a" * 65, "../a1", *(a + b for a in ("", "a", "a1") for b in bad)):
        with pytest.raises(ValueError):
            asyncio.run(taken(post, say, (id_, "skip")))
    ids = [*ALLOWED, ALLOWED]
    asyncio.run(taken(post, say, *((id_, "skip") for id_ in ids)))
    assert [call.args[2] for call in post.call_args_list] == ids
    assert [call.args[0]["id"] for call in say.call_args_list] == ids


def test_4_requests_and_8_other_commands_run_at_once() -> None:
    post = Mock(side_effect=[asyncio.Event().wait() for _ in range(12)])
    commands = [(f"a{n}", "request" if n < 5 else "skip") for n in range(14)]
    asyncio.run(taken(post, AsyncMock(), *commands))
    ran = [call.args[0] for call in post.call_args_list]
    assert ran == [*["request"] * 4, *["skip"] * 8]


def test_the_last_500_that_ran_and_the_last_500_refused_are_kept() -> None:
    done = AsyncMock(return_value=DONE)
    post = Mock(side_effect=[asyncio.sleep(9), *(done() for _ in range(503))])
    ran = [("held", "skip"), *((f"ran{n}", "skip") for n in range(501))]
    refused = [(f"no{n}", "stop") for n in range(501)]
    again = [(id_, "skip") for id_ in ("held", "ran1", "no1", "ran0", "no0")]
    asyncio.run(taken(post, AsyncMock(), *ran, *again[:2], *refused, *again))
    assert [call.args[2] for call in post.call_args_list[502:]] == ["ran0", "no0"]


def test_only_a_link_that_takes_nothing_stops_the_next_command(
    recorded: list[dict[str, Any]],
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    ends, takes, down = asyncio.Event(), asyncio.Event(), asyncio.Event()
    ran, said, pace = list[str](), list[Any](), Mock(return_value=True)
    many = [(f"b{n}", ("volume", "stop")[n % 2]) for n in range(100)]

    async def post(name: str, _args: object, _id: str) -> dict[str, Any]:
        ran.append(name)
        if name == "request":
            await ends.wait()
        return DONE

    async def say(message: object) -> None:
        await takes.wait()
        if down.is_set():
            raise ClientConnectionResetError
        said.append(message)

    async def scenario() -> None:
        asyncio.get_running_loop().set_exception_handler(lambda _loop, _told: None)
        child = Commands(post, say, lambda: 7, pace)
        child.allow(["request", "volume", "skip"])

        async def together(*commands: tuple[str, str]) -> None:
            for id_, name in commands:
                child.take({"id": id_, "name": name, "args": {}})
            for _ in range(4):
                await asyncio.sleep(0)

        takes.set()
        await together(("a1", "request"), *many[:50] * 9)
        takes.clear()
        await together(*many, ("a1", "request"))
        for id_, name in (("a2", "skip"), ("a2", "stop"), ("b0", "volume")):
            with pytest.raises(ConnectionError) as raised:
                await together((id_, name))
            assert (raised.type, raised.value.args) == (Clogged, ())
            ends.set()
            await together()
        assert len(asyncio.all_tasks()) == 102
        assert "skip" not in str(pace.mock_calls)
        takes.set()
        await together()
        down.set()
        await together(*many)
        down.clear()
        await together(("a2", "skip"), ("a1", "request"))

    asyncio.run(scenario())
    assert (recorded, caplog.text, *capfd.readouterr()) == ([], "", "", "")
    assert said[550:] == [reply(id_, 9000, {"data": {}}) for id_ in ("a1", "a2", "a1")]
    assert ran == ["request", *["volume"] * 50, "skip"]
