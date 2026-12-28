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


async def taken(post: Mock, say: AsyncMock, *steps: tuple[str, str] | int) -> int:
    child = Commands(post, say, lambda: say.call_count, rate := Mock(return_value=True))
    child.allow("request volume skip pause duck".split())
    with patch("time.monotonic", return_value=0) as now:
        for step in steps:
            if isinstance(step, int):
                now.return_value = step
                await asyncio.sleep(0)
            else:
                child.take({"id": step[0], "name": step[1], "args": {"text": FOLDER}})
    return rate.call_count


def test_only_the_key_and_the_title_of_an_error_go_out_and_a_failure_is_recorded(
    heard: list[Any], recorded: list[dict[str, Any]], capfd: Any, caplog: Any
) -> None:
    caplog.set_level(0)
    post = AsyncMock(side_effect=[answer for answer, _ in heard])
    say = AsyncMock(side_effect=ConnectionResetError)
    names = ("duck pause volume request skip".split() * 5)[: len(heard)]
    asyncio.run(taken(post, say, *((f"a{n}", name) for n, name in enumerate(names))))
    assert {*capfd.readouterr(), *(r.name for r in caplog.records)} <= {"", "asyncio"}
    for n, ((answer, part), got) in enumerate(zip(heard, say.mock_calls, strict=True)):
        assert got == call(reply(f"a{n}", n if part == AWAY else answer["rev"], part))
    assert [each["where"] for each in recorded if each["fault"]["frames"]] == names[-9:]
    assert [each["opens"] for each in recorded] == [1 < n < 7 for n in range(9)]


def test_an_id_has_1_to_64_of_the_characters_allowed(recorded: Any, capfd: Any) -> None:
    safe = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
    post, say, ids = AsyncMock(return_value=DONE), AsyncMock(), [*safe, safe, safe[:32]]
    bad = [c + b for b in ("", "b") for c in map(chr, range(1642)) if c not in safe]
    for id_ in ("", "a" * 65, "../a1", *(a + b for a in ("", "a", "a1") for b in bad)):
        with pytest.raises(Broken):
            taken(post, say, (id_, "skip")).send(None)
    assert (recorded, *capfd.readouterr()) == ([], "", "")
    asyncio.run(taken(post, say, *((id_, "skip") for id_ in ids)))
    assert [c.args[2] for c in post.call_args_list] == ids
    assert [c.args[0]["id"] for c in say.call_args_list] == ids


def test_a_burst_preserves_both_successful_and_refused_skips() -> None:
    v, req = [(str(i), "volume") for i in range(524)], [(i, "request") for i in "bcdef"]
    s0, s1, x, a = [(i, "skip") for i in ("s0", "s1", "x", "a")]
    fill = *req, *v[16:513], 11, a, ("last", "stop"), 12, a, 120, ("over", "stop")
    wait = (*fill, 121, s0, 240, x, 360, x, 400, a, 481), [*req[:4], a], ("s0", 0)
    reuse = (s1, *v[16:514], 121, *v[514:], 122, s1, 242), v[514:522], ("s1", 9)
    for end, extra, saved in (reuse, wait):
        start, ran = (*v[:8], s0, 10, *v[8:16]), [*v[:16], *extra, ("y", "volume")]
        post, say = Mock(side_effect=(asyncio.sleep(0, DONE) for _ in ran)), AsyncMock()
        assert asyncio.run(taken(post, say, *start, *end, ("y", "volume"))) == len(ran)
        assert [(c.args[2], c.args[0]) for c in post.mock_calls] == ran
        assert say.mock_calls.count(call(reply(*saved, error("session.too_many")))) == 2
    assert say.mock_calls.count(call(reply("a", DONE["rev"], {"data": {}}))) == 3
    replies = [c.args[0] for c in say.mock_calls if c.args[0]["id"] == "x"]
    assert replies == [reply("x", rev, error("session.too_many")) for rev in (524, 525)]


def test_the_last_500_that_ran_and_the_last_500_refused_are_kept() -> None:
    done, held = AsyncMock(return_value=DONE), asyncio.Event().wait()
    post = Mock(side_effect=(done() if i else held for i in range(504)))
    ran = [("held", "skip"), *((f"ran{n}", "skip") for n in range(501))]
    refused = *((f"no{n}", "stop") for n in range(500)), 3600, ("no500", "stop")
    again = [(id_, "skip") for id_ in ("held", "ran1", "no1", "ran0", "no0")]
    asyncio.run(taken(post, AsyncMock(), *ran, *again[:2], *refused, *again))
    assert [c.args[2] for c in post.call_args_list[502:]] == ["ran0", "no0"]
