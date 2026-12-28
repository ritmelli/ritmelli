import asyncio
from copy import deepcopy
from typing import Any
from unittest.mock import AsyncMock, Mock, call, patch

import pytest
from aiohttp import ClientPayloadError, ServerDisconnectedError

from ritmelli.features.conformance_test import REGISTRY, sent
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.ports.session.commands import Broken, Commands


def error(key: str, **params: str) -> dict[str, Any]:
    return {"error": {"key": key, "params": params}}


ALLOWED = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
DONE: dict[str, Any] = {"ok": True, "rev": 10**6, "data": {}, "later": 1}
FOLDER = "C:\\Users\\someone\\Music"
FAILED: Any = (OSError(FOLDER), ServerDisconnectedError(FOLDER), Exception(FOLDER), {})
CUT = (RuntimeError("answered"), ValueError(), 0, TimeoutError(), ClientPayloadError())
TEXTS = ("", "now", " tre\u0302s É 歌🎵 \t<\"&'%41?/>1 ", "https://três É\n" * 400)
JSON: Any = (None, False, True, 0, 0.43, 9**9, -2 / 3, *TEXTS, [{}, 1], {}, {"a": []})
FOUND = {"outcome": "playing_now", "title": "Three", "position": None}
AWAY = error("session.app_away")
ASKED: Any = (
    ("request", {}, error("kernel.bad_argument")),
    ("request", {"text": "three"}, {"data": FOUND}),
    ("skip", {}, error("kernel.effect_failed")),
    ("skip", {}, error("queue.play_failed", title=" Two\nÉ 歌🎵 \t<\"&'%41?/>1 ")),
    ("skip", {}, error("queue.play_failed", title="")),
    ("skip", {}, error("queue.audio_missing", title="goNe" * 999)),
    ("skip", {}, error("queue.empty")),
    ("volume", {"level": 1 / 3}, {"data": {"level": 1 / 3}}),
    ("pause", {}, {"data": None}),
    ("duck", {"db": 6.0, "ms": 2000}, {"data": {"duck": {"db": 6.0, "ms": 2000}}}),
    ("volume", {}, error("volume.needs_level_or_step")),
)


@pytest.fixture
def heard(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    monkeypatch.setattr("ritmelli.sources.mock.Resolved", Mock(side_effect=FAILED[0]))
    refs = ("mock:one", "mock:refuse", "mock:refuse", "shelf:mock:missing")
    titles = ("One", " Two\nÉ 歌🎵 \t<\"&'%41?/>1 ", "", "goNe" * 999)
    state = State().put(QueueState(tuple(map(Entry, "abcd", refs, titles))))
    app = started(request, Keeper(REGISTRY, executors("mock", EFFECT_PACKAGES), state))
    full = {"title": "goNe" * 999, "b": {"c": {"d": 1}}} | {str(v): v for v in JSON}
    real: list[Any] = [(DONE | {"data": deepcopy(d)}, {"data": d}) for d in ({}, full)]
    for name, args, part in ASKED:
        monkeypatch.setattr(REGISTRY.commands[name], "EXAMPLE", args)
        answer = sent(app, name, [(Role.REMOTE, "")])[0][1]
        real.append((answer | {"rev": 9 * answer["rev"]}, part))
    return [*real, *((e, AWAY) for e in (*FAILED, *CUT))]


def reply(id_: str, rev: int, part: dict[str, Any]) -> dict[str, Any]:
    return {"type": "reply", "id": id_, "ok": "data" in part, "rev": rev, **part}


async def taken(post: Mock, say: AsyncMock, *commands: tuple[str, str]) -> Commands:
    child = Commands(post, say, lambda: say.call_count, lambda _: True)
    child.allow({name for _, name in commands if name != "stop"})
    for id_, name in commands:
        child.take({"id": id_, "name": name, "args": {"text": FOLDER}})
    return child


def test_only_the_key_and_the_title_of_an_error_go_out_and_a_failure_is_recorded(
    heard: list[Any], recorded: list[dict[str, Any]], capfd: Any, caplog: Any
) -> None:
    caplog.set_level(0)
    post = AsyncMock(side_effect=[answer for answer, _ in heard])
    say = AsyncMock(side_effect=ConnectionResetError)
    names = ("duck pause volume request skip".split() * 5)[: len(heard)]
    asyncio.run(taken(post, say, *((f"a{n}", name) for n, name in enumerate(names))))
    assert {*capfd.readouterr(), *(r.name for r in caplog.records)} <= {"", "asyncio"}
    assert [c.args[0] for c in say.call_args_list] == [
        reply(f"a{n}", n if part == AWAY else answer["rev"], part)
        for n, (answer, part) in enumerate(heard)
    ]
    assert [each["where"] for each in recorded if each["fault"]["frames"]] == names[-9:]
    assert [each["opens"] for each in recorded] == [1 < n < 7 for n in range(9)]


def test_an_id_has_1_to_64_of_the_characters_allowed(recorded: Any, capfd: Any) -> None:
    post, say = AsyncMock(return_value=DONE), AsyncMock()
    bad = [c + b for b in ("", "b") for c in map(chr, range(1642)) if c not in ALLOWED]
    for id_ in ("", "a" * 65, "../a1", *(a + b for a in ("", "a", "a1") for b in bad)):
        with pytest.raises(Broken):
            taken(post, say, (id_, "skip")).send(None)
    assert (recorded, *capfd.readouterr()) == ([], "", "")
    ids = [*ALLOWED, ALLOWED, ALLOWED[:32]]
    asyncio.run(taken(post, say, *((id_, "skip") for id_ in ids)))
    assert [c.args[2] for c in post.call_args_list] == ids
    assert [c.args[0]["id"] for c in say.call_args_list] == ids


@patch("time.monotonic", return_value=0)
def test_a_refused_skip_stays_refused_after_a_burst(now: Mock) -> None:
    names = ["request"] * 5 + ["volume"] * 8 + ["skip"] + ["volume"] * 569
    post, say = Mock(side_effect=(asyncio.sleep(0, DONE) for _ in names)), AsyncMock()

    async def burst() -> None:
        child = await taken(post, say, *((str(i), n) for i, n in enumerate(names)))
        await asyncio.sleep(0)
        for now.return_value, id_ in ((13.5, "13"), (120, "x"), (240, "x"), (361, "y")):
            name = "volume" if id_ == "y" else "skip"
            child.take({"id": id_, "name": name, "args": {"text": FOLDER}})

    asyncio.run(burst())
    assert [c.args[0] for c in post.mock_calls] == ["request"] * 4 + ["volume"] * 9
    assert say.mock_calls.count(call(reply("13", 1, error("session.too_many")))) == 2
    say.assert_any_call(reply("x", len(names) + 2, error("session.too_many")))


@patch("time.monotonic", iter(range(0, 10**9, 3600)).__next__)
def test_the_last_500_that_ran_and_the_last_500_refused_are_kept() -> None:
    done = AsyncMock(return_value=DONE)
    post = Mock(side_effect=[asyncio.sleep(9), *(done() for _ in range(503))])
    ran = [("held", "skip"), *((f"ran{n}", "skip") for n in range(501))]
    refused = [(f"no{n}", "stop") for n in range(501)]
    again = [(id_, "skip") for id_ in ("held", "ran1", "no1", "ran0", "no0")]
    asyncio.run(taken(post, AsyncMock(), *ran, *again[:2], *refused, *again))
    assert [c.args[2] for c in post.call_args_list[502:]] == ["ran0", "no0"]
