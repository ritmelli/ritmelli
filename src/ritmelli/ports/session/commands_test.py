import asyncio
import random
from collections import Counter
from collections.abc import Callable
from copy import deepcopy
from typing import Any
from unittest.mock import AsyncMock, Mock, call, patch
from weakref import WeakSet

import pytest
from aiohttp import ClientPayloadError, ServerDisconnectedError

from ritmelli.features.conformance_test import REGISTRY, sent
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.ports.session import commands as cmd
from ritmelli.ports.session.pace import Pace
from ritmelli.ports.session.relay_test import FROM_PC, LIMITS


def error(key: str, **params: str) -> dict[str, Any]:
    return {"error": {"key": key, "params": params}}


def reply(id_: str, rev: int, part: dict[str, Any]) -> dict[str, Any]:
    return {"type": "reply", "id": id_, "ok": "data" in part, "rev": rev, **part}


DONE = reply("a", 10**6, {"data": {"title": "One"}})
FOLDER = r"C:\Collections\PrivatePlaylist"
FAILED: Any = (OSError(FOLDER), ServerDisconnectedError(FOLDER), Exception(FOLDER), {})
CUT = (RuntimeError("answered"), ValueError(), 0, TimeoutError(), ClientPayloadError())
TEXTS = ("", "now", " tre\u0302s É 歌🎵 \t<\"&'%41?/>1 ", "https://três É\n" * 400)
JSON: Any = (None, False, True, 0, 0.43, 9**9, -2 / 3, *TEXTS, [{}, 1], {}, {"a": []})
TITLES = ("One", " Two\nÉ 歌🎵 \t<\"&'%41?/>1 ", "", "goNe" * 999)
ERR = reply("s", 3, error("queue.empty"))
AWAY = error("session.app_away")
ASKED: Any = (
    ("request", {}, error("kernel.bad_argument")),
    ("request", {"text": "three"}, {"data": FROM_PC["a reply with data"]["data"]}),
    ("skip", {}, error("kernel.effect_failed")),
    *(("skip", {}, error("queue.play_failed", title=t)) for t in TITLES[1:3]),
    ("skip", {}, error("queue.audio_missing", title=TITLES[3])),
    ("skip", {}, error("queue.empty")),
    ("volume", {"level": 1 / 3}, {"data": {"level": 1 / 3}}),
    ("pause", {}, {"data": None}),
    ("duck", {"db": 6.0, "ms": 2000}, {"data": {"duck": {"db": 6.0, "ms": 2000}}}),
    ("volume", {}, error("volume.needs_level_or_step")),
)
IDS = [form.format(n) for n in range(300) for form in ("{}", "a_{:->62}", "A_{:->62}")]
OTHERS = "duck move pause play play_queued previous remove resume skip volume".split()
OFFERED = (*["request"] * 4, *OTHERS, "play_test_tone", "warm_up") * 3
NEVER_OFFERED = ("../play", "SKIP", " skip", "", *("skip" + c for c in " \n\0/"))
NAMES = (*OFFERED, *NEVER_OFFERED, "warm-up", "skip?a", "%73kip")
ARGS = [(k, v) for k in "T exact_title id level mode qid text to".split() for v in JSON]
ARGS.extend([("db", 9.0), ("ms", -9)])
ONE: dict[str, dict[str, object]] = {"request": {"text": FOLDER, "another": True}}
ONE.update(volume={"step": "down"}, previous={"track": True})
ONE["play"] = {"id": "r1", "start": 2, "resume": True, "repeat": True, "on_top": False}
TWO: dict[str, dict[str, object]] = {"request": {"text": "three", "mode": "queue"}}
TWO["play"] = {"id": "r2", "on_top": False, "repeat": False}
CASES = {1: ONE, 2: TWO, 3: {"play": ONE["play"] | {"resume": False, "on_top": True}}}
for size, key in enumerate(("start", "resume", "repeat", "on_top")):
    CASES[size + 4] = {"play": {"id": "r1", key: (3.5, True, False, False)[size]}}
CHANGES: dict[str, tuple[Any, ...]] = {"link": ("takes", "holds", "drops")}
CHANGES["offered"] = ((), OFFERED, OFFERED, OFFERED[1:15:2], OTHERS[4:])
CHANGES.update(fits=(True, True, False), rev=(0, 101, 102))
STEPS = (*["take"] * 9, *["end"] * 3, *["torn"] * 2, *CHANGES)
HOURS = iter(range(0, 10**12, 3600)).__next__
V = [(str(i), "volume") for i in range(int(cmd.REPLIES_KEPT))]
NO = [(f"no{i}", "stop") for i in range(len(V) + 1)]
type Step = tuple[str, str] | int


@pytest.fixture
def heard(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    monkeypatch.setattr("ritmelli.sources.mock.Resolved", Mock(side_effect=FAILED[0]))
    refs = ("mock:one", "mock:refuse", "mock:refuse", "shelf:mock:missing")
    state = State().put(QueueState(tuple(map(Entry, "abcd", refs, TITLES))))
    app = started(request, Keeper(REGISTRY, executors("mock", EFFECT_PACKAGES), state))
    full = {"title": TITLES[3], "b": {"c": {"d": 1}}} | {str(v): v for v in JSON}
    real: list[Any] = [(DONE | {"data": deepcopy(d)}, {"data": d}) for d in ({}, full)]
    for name, args, part in ASKED:
        monkeypatch.setattr(REGISTRY.commands[name], "EXAMPLE", args)
        answer = sent(app, name, [(Role.REMOTE, "")])[0][1]
        real.append((answer | {"rev": 9 * answer["rev"], "later": 1}, part))
    return [*real, *((e, AWAY) for e in (*FAILED, *CUT))]


async def taken(post: Mock, say: AsyncMock, *steps: Step, paced: int = 0) -> list[Any]:
    with patch("time.monotonic", return_value=0) as now:
        rate = Mock(wraps=Pace(now).allows) if paced else Mock(return_value=True)
        child = cmd.Commands(post, say, lambda: say.call_count, rate)
        child.allow("request volume skip pause duck previous".split())
        for step in steps:
            if isinstance(step, int):
                now.return_value = step
                await asyncio.sleep(0)
            else:
                args = {"-1": {}, "m0": {"level": 0}}.get(step[0], ONE.get(step[1], {}))
                child.take({"id": step[0], "name": step[1], "args": args})
    assert rate.call_count == (paced or post.call_count)
    return [(c.args[2], c.args[0]) for c in post.call_args_list]


def test_errors(heard: list[Any], recorded: list[Any], capfd: Any, caplog: Any) -> None:
    caplog.set_level(0)
    post = AsyncMock(side_effect=[answer for answer, _ in heard])
    say = AsyncMock(side_effect=ConnectionResetError)
    names = ("duck pause volume request skip".split() * 5)[: len(heard)]
    asyncio.run(taken(post, say, *((f"a{n}", name) for n, name in enumerate(names))))
    assert capfd.readouterr() == ("", "") and "PrivatePlaylist" not in caplog.text
    for n, ((answer, part), got) in enumerate(zip(heard, say.mock_calls, strict=True)):
        assert got == call(reply(f"a{n}", n if part == AWAY else answer["rev"], part))
    assert [each["where"] for each in recorded if each["fault"]["frames"]] == names[-9:]
    assert [each["opens"] for each in recorded] == [1 < n < 7 for n in range(9)]


def test_an_id_has_1_to_64_of_the_characters_allowed(recorded: Any, capfd: Any) -> None:
    safe = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
    post, say = Mock(side_effect=(asyncio.sleep(0, DONE) for _ in safe)), AsyncMock()
    bad = [c + b for b in ("", "b") for c in map(chr, range(1642)) if c not in safe]
    child, ids = cmd.Commands(post, say, int, bool), [*safe, safe, safe[:32]]
    for id_ in ("", "a" * 65, "../a1", *(a + b for a in ("", "a", "a1") for b in bad)):
        with pytest.raises(cmd.Broken):
            child.take({"id": id_, "name": "skip", "args": {}})
    assert (recorded, *capfd.readouterr()) == ([], "", "")
    mix = [(i, "request" if i.isupper() else "skip") for i in ids]
    assert [i for i, _ in asyncio.run(taken(post, say, *mix, 0))] == [*"abcdefghABCD"]
    assert Counter(c.args[0]["id"] for c in say.call_args_list) == Counter(ids)


def test_a_burst_preserves_both_successful_and_refused_skips() -> None:
    k, w, n = int(cmd.OTHERS_AT_ONCE), int(cmd.LOST_S), int(cmd.REQUESTS_AT_ONCE)
    req, base, t = [(f"r{i}", "request") for i in range(n)], len(V) + 2 * k + n, w + 1
    first, second, last = ([(f"{p}{i}", "volume") for i in range(k)] for p in "ABC")
    (s0, s1, a, s, z), x = [(i, "skip") for i in "s0 s1 a s z".split()], ("x", "volume")
    post, out = AsyncMock(side_effect=[OSError] * len(V) + [DONE, DONE]), AsyncMock()
    burst = *V, a, *NO[:-2], (pause := ("p", "pause")), NO[-2], z
    assert asyncio.run(taken(post, out, *burst)) == [*V, a, pause]
    assert [c.args[0]["ok"] for c in out.call_args_list[-3:]] == [True, False, False]
    fill = *req, ("f", "request"), *V[:-3], 11, a, s, NO[0], a, x, 12, x, a
    wait = *fill, w, NO[1], t, s0, 2 * w, z, 3 * w, z, 3 * w + 40, a, 4 * w + 1
    batch = req[0], s1, *V[:-2], req[0], t, *last, *V[-2:], t, z, t + 1, s1, 2 * t
    reuse, cap = (batch, [req[0], *last], ("s1", k + 1)), error("session.too_many")
    for end, extra, saved in (reuse, (wait, [*req, a, s], ("s0", 0))):
        ran, say = [*first, *second, *extra, y := ("y", "volume")], AsyncMock()
        ask = Mock(side_effect=(asyncio.sleep(0, ERR if c == s else DONE) for c in ran))
        assert asyncio.run(taken(ask, say, *first, s0, 10, *second, *end, y)) == ran
        assert say.mock_calls.count(call(reply(*saved, cap))) == 2
        assert [r["ok"] for (r,), _ in say.call_args_list if r["id"] == "r0"] == [True]
    ds, seen = (0, 3, 7, 8), [r for (r,), _ in say.call_args_list if r["id"] in "xasz"]
    x1, x2, z1, z2 = [reply(i, base + d, cap) for i, d in zip("xxzz", ds, strict=True)]
    assert seen == [x1, DONE, ERR, x2, DONE, z1, z2, DONE]
    drag = range(-LIMITS["command_burst"], 60 * (seconds := LIMITS["heartbeat_s"]))
    moves = [step for i in drag for step in (1 + i // 60, (f"v{i}", "volume"))]
    send, said = AsyncMock(return_value=DONE), AsyncMock()
    posts = asyncio.run(taken(send, said, *moves, seconds + 1, z, paced=len(drag)))
    assert z not in posts and said.call_args == call(reply("z", len(drag), cap))


@pytest.mark.parametrize("failure", [ConnectionResetError, ClientPayloadError])
def test_keep_completed_and_refused_history(failure: type[Exception]) -> None:
    bad, away = reply("-1", 7, ASKED[-1][2]), reply("l", len(V) + 1, AWAY)
    back, zero = reply("p", 5, {"data": {"did": "previous"}}), {"data": {"level": 0}}
    old = [DONE, back, reply("t", 6, {"data": None}), bad, reply("m0", 8, zero)]
    say, first = AsyncMock(), [failure, asyncio.sleep(0, ERR), asyncio.Event().wait()]
    done = AsyncMock(side_effect=deepcopy(old) + [DONE] * (len(V) + 3))
    post = Mock(side_effect=iter(lambda: first.pop() if first else done(), None))
    saved = ("l", "skip"), ("a", "skip"), ("p", "previous"), ("t", "pause")
    ran = ("held", "request"), ("s", "skip"), *saved, ("-1", "volume"), ("m0", "volume")
    m, w = [(i, "volume") for i in "v held 1 0 no1 no0".split()], int(cmd.LOST_S)
    full = *NO[:-2], 60, *ran[:2], NO[-2], 62, w + 1, *ran[2:], *V, w + 61, *ran[1:]
    end = w + 62, ran[1], *m[:2], 2 * w + 1, *ran[2:], 3600, *m[2:4], NO[-1], *m[4:]
    assert asyncio.run(taken(post, say, *full, *end)) == [*ran, *V, m[0], m[3], m[5]]
    assert all(say.mock_calls.count(call(r)) == 3 for r in (*old, ERR, away))


class Session(cmd.Commands):
    def __init__(self, seed: int, kept: int, answers: list[Any]) -> None:
        self.seed, self.kept, self.answers = seed, slice(-kept, None), answers
        self.now = now = {kind: values[0] for kind, values in CHANGES.items()}
        self.got = got = Mock(allows=Mock(side_effect=iter(lambda: now["fits"], None)))
        super().__init__(self.post, self.say, lambda: now["rev"], got.allows)
        self.draw, self.last, self.waiting = random.Random(seed), 0, 0
        self.running, self.ending = dict[str, str](), dict[str, Any]()
        self.ran, self.refused = list[dict[str, Any]](), list[dict[str, Any]]()
        self.expected, self.ended = list[Any](), WeakSet[Any]()

    async def until(self, free: Callable[[], bool]) -> None:
        try:
            while not free():
                await asyncio.sleep(0)
        finally:
            for _ in range(self.draw.choice((0, 0, 1, 2, 30, 30))):
                await asyncio.sleep(0)

    async def post(self, name: str, args: object, id_: str) -> Any:
        self.got.asked(name, args, id_)
        self.running[id_] = name
        await self.until(lambda: id_ in self.ending)
        (answer, part), _ = self.ending.pop(id_), self.running.pop(id_)
        self.ran.append(reply(id_, (self.now if part == AWAY else answer)["rev"], part))
        self.expected.append(call.said(self.ran[-1]))
        if isinstance(answer, Exception):
            raise deepcopy(answer)
        return answer

    async def say(self, reply: object) -> None:
        self.got.said(reply)
        self.waiting += 1
        await self.until(lambda: self.now["link"] != "holds")
        self.waiting -= 1
        if self.now["link"] == "drops":
            raise ConnectionResetError
        self.ended.add(asyncio.current_task())

    def step(self) -> str:
        draw, now, one, k = self.draw, self.now, self.draw.choice, self.kept
        if (kind := one(STEPS)) == "end":
            self.ending |= {one([*self.running, IDS[self.last + 1]]): one(self.answers)}
            return kind
        if kind in CHANGES:
            now[kind] = one(CHANGES[kind])
            self.allow(iter(now["offered"]))
            return kind
        self.last += draw.random() < 0.6
        id_ = IDS[self.last - one((0, draw.randrange(16)))]
        name, kw = one(NAMES), dict(draw.sample(ARGS, draw.randrange(16)))
        args = kw if (torn := kind == "torn") else CASES.get(len(kw), {}).get(name, kw)
        message = {"type": "command", "id": id_, "name": name, "args": args, "later": 1}
        if torn:
            f, *own = one((("id", "{}", "abc."), ("name",), ("args", "{}")))
            ty, vs = type(message.pop(f)), (*JSON, 7, 0.0, [], [id_], *own)
            message |= one([{}, *({f: v} for v in vs if type(v) is not ty or v in own)])
        requests = [*self.running.values()].count("request")
        full = requests >= 2 if name == "request" else len(self.running) - requests >= 3
        again = [call.said(r) for r in self.ran[k] + self.refused[k] if r["id"] == id_]
        absent = reply(id_, now["rev"], error("session.not_offered"))
        many = reply(id_, now["rev"], error("session.too_many"))
        rows: tuple[tuple[str, bool, list[Any]], ...] = (
            ("torn", torn, [call.raised(cmd.Broken, (), True)]),
            ("in progress", id_ in self.running, []),
            ("again", again != [], again),
            ("refuse unoffered", name not in now["offered"], [call.said(absent)]),
            ("refuse full", full, [call.said(many)]),
            ("refuse pace", not now["fits"], [call.allows(name), call.said(many)]),
            ("runs", True, [call.allows(name), call.asked(name, args, id_)]),
        )
        (rule, _, calls), given = next(row for row in rows if row[1]), deepcopy(message)
        self.expected += calls
        self.refused += [calls[-1].args[0]] if rule.startswith("refuse") else []
        try:
            self.take(given)
        except Exception as raised:
            self.got.raised(type(raised), raised.args, isinstance(raised, ValueError))
        assert str(given) == str(message)
        return rule

    async def sequence(self) -> list[str]:
        loop, seed, broke = asyncio.get_running_loop(), self.seed, set[str]()
        loop.set_exception_handler(lambda _, e: broke.add(repr(e.get("exception"))))
        idle, log = (seed % 2 == 0, seed % 4 < 2), list[str]()
        while seed and (len(log) < 150 or (not self.running, not self.waiting) != idle):
            log.append(self.step())
            await self.until(lambda: True)
            assert str([*self.got.mock_calls]) == str(self.expected), (seed, len(log))
            assert len(asyncio.all_tasks()) == 1 + len(self.running) + self.waiting
            assert len(self.ended) < 60, seed
            del self.got.mock_calls[:], self.expected[:]
        self.ending |= dict.fromkeys(self.running, self.answers[0])
        closing = asyncio.Task(self.close(), loop=loop, eager_start=True)
        self.take({"id": "late", "name": "skip", "args": {}})
        await asyncio.wait_for(asyncio.gather(closing, asyncio.sleep(0)), 10**7)
        any(map(self.take, [{}, *self.ran, *self.refused]))
        left = [*self._running, *self.got.mock_calls, *self.ended, *asyncio.all_tasks()]
        assert left == [asyncio.current_task()] and broke <= {"ConnectionResetError()"}
        await self.close()
        return log


@patch.multiple("time", monotonic=HOURS, time=HOURS, perf_counter=HOURS)
@patch.multiple("ritmelli.ports.session.commands", REQUESTS_AT_ONCE=2, OTHERS_AT_ONCE=3)
def test_commands_in_any_order_bring_what_the_rules_say(heard: list[Any]) -> None:
    decided = Counter(asyncio.run(Session(0, 1, heard).sequence()))
    for seed, kept in zip(range(4821, 4861), [1, 5, 5, 5, 5] * 8, strict=True):
        with patch("ritmelli.ports.session.commands.REPLIES_KEPT", kept):
            decided.update(asyncio.run(Session(seed, kept, heard).sequence()))
    assert [n > 50 for n in decided.values()] == [True] * 12, decided
