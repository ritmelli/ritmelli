import asyncio
import json
import string
from asyncio import Future
from collections import Counter
from collections.abc import Mapping
from contextlib import nullcontext
from random import Random
from typing import Any
from unittest.mock import patch
from weakref import WeakSet

import aiohttp
import pytest

import ritmelli.features
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State, message
from ritmelli.kernel.codec import bad_argument, encode
from ritmelli.kernel.command import discover
from ritmelli.kernel.contract import contract
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.ports.session import commands
from ritmelli.ports.session.commands import Broken, Clogged, Commands
from ritmelli.ports.session.cut import CUT_TEXT_LETTERS, TEXT_MESSAGE_BYTES
from ritmelli.ports.session.cut_test import LETTER
from ritmelli.ports.session.local_app_test import by_token, linked
from ritmelli.ports.session.relay_test import FROM_SERVER, SHARED
from ritmelli.transports.http_local_test import Client, served

type Raw = dict[str, Any]
type Answer = str | type[Exception]

SEED = 7
OFFERED = ("request", "skip", "previous", "volume")
ID = string.ascii_letters + string.digits + "_-"
SKIP = FROM_SERVER["a command with no arguments"]
BROKEN: list[Raw] = [
    *(json.loads(each["text"]) for each in SHARED["refused_from_server"][2:]),
    *(SKIP | {"id": each} for each in ("", ID + "a", "a\n", "\u0663", None, 1, ["a"])),
    *(SKIP | {"id": f"a{chr(n)}a"} for n in range(256) if chr(n) not in ID),
    *(SKIP | {"name": each} for each in (None, True, 1, ["skip"])),
    *(SKIP | {"args": each} for each in (None, "", "{}", 0, False)),
]
FOLDER = r"C:\Users\someone\Music\One.mp3"
TITLE = "A longer title, with \u00e9 " * 50
REASON = bad_argument("text", "cannot_be", given=FOLDER).params["reason"]
WORDS = {"text": "", "mode": "queue", "another": True, "of": [0, {"deep": None}]}
PLAY = {"id": "r1", "start": 2.5, "resume": True, "repeat": None, "on_top": False}
MOVE = {"qid": "q1", "to": 0, "db": 6.5, "ms": 9, "exact_title": True, "text": TITLE}
ARGS: list[Raw] = [{}, {"level": 0}, {"step": "up"}, {"track": True}, WORDS, PLAY, MOVE]
SONG = {"title": TITLE, "at": 0, "of": [None, ""]}
DONE: list[Raw] = [{"ok": True, "rev": 9, "data": each} for each in (None, {}, SONG)]


def error(key: str, /, **params: str) -> Raw:
    return {"ok": False, "error": {"key": key, "params": params}}


def refused(module: str, key: str, shown: Raw, /, **hidden: Any) -> tuple[str, Raw]:
    said = message(f"ritmelli.{module}", key, **shown, **hidden)
    whole = {"ok": False, "rev": 999, "error": said}
    return encode(whole), {"rev": 999, **error(key, **shown)}


GONE = aiohttp.ClientError, aiohttp.ServerDisconnectedError
FAULTS: tuple[Answer, ...] = TimeoutError, RuntimeError, "{}"
ANSWERS: list[tuple[Answer, Raw]] = [
    *((encode(each), each) for each in DONE),
    refused("features.queue", "queue.empty", {}),
    refused("features.queue", "queue.play_failed", {"title": TITLE}, detail=FOLDER),
    refused("features.queue", "queue.audio_missing", {"title": ""}),
    refused("kernel", "kernel.effect_failed", {}, detail=FOLDER),
    refused("kernel", "kernel.bad_argument", {}, name="text", reason=REASON),
    refused("features.mix", "volume.needs_level_or_step", {}),
    *((each, error("session.app_away")) for each in (*GONE, *FAULTS)),
]


class Session:
    """An app that answers when the test says so and a link that the test holds, on a
    clock that only the test moves. What reached each one is kept as text, next to what
    is due there by the rules alone."""

    def __init__(self, name: str, *most: int) -> None:
        self.steps = [name]
        self.most = most
        self.at: int = 1000
        self.rev: int = 24
        self.passes = True
        self.offered: tuple[str, ...] = ()
        self.app: list[str] = []
        self.link: list[str] = []
        self.pace: list[str] = []
        self.due: tuple[list[str], list[str], list[str]] = [], [], []
        self.answers: dict[str, Future[Answer]] = {}
        self.running: dict[str, str] = {}
        self.replied: dict[str, tuple[int, str]] = {}
        self.holds = False
        self.held: list[Future[bool]] = []
        self.waits = 0
        self.tasks = WeakSet[Any]()
        self.commands = Commands(self.post, self.say, lambda: self.rev, self.allows)
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda _, lost: self.app.append(str(lost)))
        patch.object(loop, "time", lambda: self.at).start()

    def offers(self, *names: str) -> None:
        self.offered = names
        self.commands.allow(iter(names))

    async def post(self, name: str, args: Mapping[str, object], id_: str) -> Raw:
        self.tasks.add(asyncio.current_task())
        self.app.append(json.dumps([name, args, id_]))
        self.answers[id_] = Future()
        try:
            answer = await self.answers[id_]
        finally:
            for _ in range(30 if self.answers[id_].cancelled() else 5):
                await asyncio.sleep(0)
        if isinstance(answer, str):
            return json.loads(answer)
        raise answer(FOLDER)

    async def say(self, said: Mapping[str, object]) -> None:
        self.tasks.add(asyncio.current_task())
        self.link.append(json.dumps(said, sort_keys=True))
        lost = len(self.link) % 2 == 1
        if self.holds:
            self.held.append(Future())
            lost = await self.held[-1]
        if lost:
            raise OSError

    def allows(self, name: str) -> bool:
        self.pace.append(name)
        return self.passes

    def rule(self, id_: str, name: str) -> str:
        asks, (requests, others, kept, waiting) = name == "request", self.most
        alike = [each for each in self.running.values() if (each == "request") == asks]
        rules = {
            "still running": id_ in self.running,
            "clogged": self.waits >= waiting,
            "sent again": id_ in self.replied,
            "far too many": len(self.replied) + len(self.running) >= kept,
            "session.not_offered": name not in self.offered,
            "session.too_many": len(alike) >= (requests if asks else others),
            "past the pace": not self.passes,
            "runs": True,
        }
        return next(rule for rule, holds in rules.items() if holds)

    def comes(self, id_: str, name: str, args: Raw, /) -> str:
        rule, asked = self.rule(id_, name), json.dumps([name, args, id_])
        self.steps.append(f"{name} {id_[:9]}: {rule}")
        raised = {"clogged": Clogged, "far too many": Broken}.get(rule)
        with pytest.raises(raised) if raised else nullcontext():
            self.commands.take(SKIP | {"id": id_, "name": name, "args": args})
        if rule in ("past the pace", "runs"):
            self.due[2].append(name)
        if rule == "runs":
            self.running[id_] = name
            self.due[0].append(asked)
        elif rule == "sent again":
            self.goes_out(self.replied[id_][1])
        elif rule != "still running" and not raised:
            key = "session.too_many" if rule == "past the pace" else rule
            self.replies(id_, error(key))
        return rule

    def replies(self, id_: str, said: Raw, /) -> None:
        whole = {"type": "reply", "id": id_, "rev": self.rev, **said}
        self.replied[id_] = self.at, json.dumps(whole, sort_keys=True)
        self.goes_out(self.replied[id_][1])

    def goes_out(self, said: str, /) -> None:
        self.due[1].append(said)
        self.waits += self.holds

    async def lets_go(self, *ends: str) -> None:
        self.steps.append(f"the link lets {len(ends)} go, holds: {self.holds}")
        self.waits -= len(ends)
        for end in ends:
            if end == "cancelled":
                self.held.pop().cancel()
            else:
                self.held.pop().set_result(end == "lost")
        await self.checked()

    async def ends(self, id_: str, answer: Answer, said: Raw, /) -> None:
        self.steps.append(f"the app ends {id_[:9]}")
        del self.running[id_]
        self.replies(id_, said)
        self.answers[id_].set_result(answer)
        await self.checked()

    async def moves(self, seconds: int, /) -> None:
        self.steps.append(f"{seconds} s later")
        self.at += seconds
        old = self.at - 180
        self.replied = {k: each for k, each in self.replied.items() if each[0] > old}
        await self.checked()

    async def changes(self, draw: Random, /) -> None:
        self.rev += 1
        now = draw.random()
        if now < 0.6 and self.running:
            await self.ends(draw.choice([*self.running]), *draw.choice(ANSWERS))
        elif now < 0.75:
            one = self.holds and draw.random() < 0.5
            left = 1 if one and self.held else len(self.held)
            self.holds = one or not self.holds
            await self.lets_go(*draw.choices(("taken", "lost", "cancelled"), k=left))
        elif now < 0.9:
            await self.moves(draw.choice((1, 60, 179, 180)))
            self.passes = draw.random() < 0.8
            self.offers(*draw.choice((OFFERED, OFFERED[1:], ("mute", "skip"))))

    async def closes(self) -> None:
        if self.comes("late", "skip", {}) == "runs":
            self.due[0].pop()
        loop = asyncio.get_running_loop()
        closing = asyncio.Task(self.commands.close(), loop=loop, eager_start=True)
        for each in (BROKEN[0], SKIP, *(SKIP | {"id": id_} for id_ in self.replied)):
            self.commands.take(each)
        await closing
        assert len(asyncio.all_tasks()) == 1, f"{self.steps[0]}: {self.steps[-5:]}"
        self.running.clear()
        self.waits = 0
        await self.checked()

    async def checked(self) -> None:
        for _ in range(10):
            await asyncio.sleep(0)
        said = f"{self.steps[0]}, step {len(self.steps)}, the last: {self.steps[-5:]}"
        app, link, pace = self.due
        same = self.app == app, self.link == link, self.pace == pace
        assert same == (True, True, True), said
        alive = len(self.running) + self.waits
        assert len(asyncio.all_tasks()) - 1 == len(self.tasks) == alive, said


def test_in_any_order_what_runs_and_what_goes_out_is_what_the_rules_say(
    monkeypatch: pytest.MonkeyPatch, recorded: list[Raw]
) -> None:
    monkeypatch.setattr(commands, "REQUESTS_AT_ONCE", 2)
    monkeypatch.setattr(commands, "OTHERS_AT_ONCE", 3)
    monkeypatch.setattr(commands, "MOST_KEPT", 20)
    monkeypatch.setattr(commands, "REPLIES_WAITING", 3)
    draw, decided = Random(SEED), Counter[str]()

    async def drawn(n: int) -> None:
        session, ids = Session(f"seed {SEED}, session {n}", 2, 3, 20, 3), ["early"]
        session.comes("early", "skip", {})
        session.offers(*OFFERED)
        for _ in range(60):
            for _ in range(draw.choice((0, 1, 1, 4))):
                ids.append(f"-{len(ids)}_{ID}"[: draw.choice((9, 64))])
                id_ = draw.choice((ids[-1], ids[-1], *ids[-20:]))
                name = draw.choice((*OFFERED, "mute"))
                decided[session.comes(id_, name, draw.choice(ARGS))] += 1
            await session.checked()
            await session.changes(draw)
        for each in BROKEN:
            with pytest.raises(Broken):
                session.commands.take(each)
        decided["closed with a task left"] += len(asyncio.all_tasks()) > 1
        await session.closes()

    for n in range(200):
        asyncio.run(drawn(n))
    assert len(decided) == 9
    assert min(decided.values()) > 50, decided
    told = {(each["fault"]["type"], each["opens"]) for each in recorded}
    opened = {(each, True) for each in ("TimeoutError", "RuntimeError", "KeyError")}
    assert told == opened | {(each.__name__, False) for each in GONE}
    assert {each["where"] for each in recorded} == {*OFFERED, "mute"}


def test_minutes_later_a_command_sent_again_gets_its_first_reply() -> None:
    async def said() -> None:
        session = Session("minutes later", 4, 8, 20_000, 100)
        session.offers(*OFFERED)
        for n, id_ in enumerate("abcdeABCDEFGHI"):
            session.comes(id_, "request" if n < 5 else "volume", {})
        for n in range(600):
            await session.checked()
            await session.ends(next(iter(session.running)), *ANSWERS[2])
            session.comes(f"ran{n}", "volume", {})
        await session.checked()
        while session.running:
            await session.ends(next(iter(session.running)), *ANSWERS[2])
        for n in range(19_999 - len(session.replied)):
            session.comes(f"mute{n}", "mute", {})
        last = [session.comes(id_, "skip", {}) for id_ in ("last", "new")]
        assert last == ["runs", "far too many"]
        await session.checked()
        await session.ends("last", *ANSWERS[2])
        ids = [*session.replied]
        session.comes("new", "skip", {})
        await session.moves(179)
        for id_ in ids:
            session.comes(id_, "skip", {})
        await session.moves(1)
        session.comes("a", "request", {})
        await session.checked()

    asyncio.run(said())


def test_with_100_replies_waiting_in_the_link_no_other_command_is_taken() -> None:
    async def said() -> None:
        session = Session("a link that holds", 4, 8, 20_000, 100)
        session.offers(*OFFERED)
        session.holds = True
        for n in range(99):
            session.comes(f"mute{n}", "mute", {})
        session.comes("mute0", "mute", {})
        with pytest.raises(ConnectionError):
            session.commands.take(SKIP)
        again = [session.comes(id_, "skip", {}) for id_ in ("new", "mute0")]
        assert again == ["clogged", "clogged"]
        await session.checked()

    asyncio.run(said())


def with_texts(title: str, other: str) -> list[Raw]:
    asked = {"outcome": other, "title": title, "position": 12}
    return [
        {"ok": True, "rev": 9, "data": {"ref": other, "title": title}},
        {"ok": True, "rev": 9, "data": asked},
        {"rev": 9, **error("queue.play_failed", title=title)},
    ]


def test_only_a_reply_that_reaches_the_limit_keeps_the_start_of_its_texts() -> None:
    async def said() -> None:
        session = Session("replies around the limit", 4, 8, 20_000, 100)
        session.offers(*OFFERED)
        full, first = int(TEXT_MESSAGE_BYTES), int(CUT_TEXT_LETTERS)
        for size, most in ((full - 1, None), (full, first)):
            for n, bare in enumerate(with_texts("", TITLE)):
                id_ = f"{size}_{n}"
                room = size - len(json.dumps({"type": "reply", "id": id_, **bare}))
                title = "1".ljust(room, "x")
                session.comes(id_, "skip", {})
                await session.checked()
                answer = json.dumps(with_texts(title, TITLE)[n])
                due = with_texts(title[:most], TITLE[:most])[n]
                await session.ends(id_, answer, due)
                assert session.comes(id_, "skip", {}) == "sent again"
                await session.checked()

    asyncio.run(said())


def test_a_skip_to_a_huge_title_replies_with_its_first_letters(
    request: pytest.FixtureRequest,
) -> None:
    huge, fits = f"1{LETTER * 175_000}", LETTER * 150_000
    songs = {"mock:one": huge, "mock:refuse": huge, "mock:two": fits}
    queue = QueueState(tuple(Entry(ref, ref, title) for ref, title in songs.items()))
    registry, mocks = discover(ritmelli.features), executors("mock", EFFECT_PACKAGES)
    keeper = started(request, Keeper(registry, mocks, State().put(queue)))
    revs: list[int] = []

    async def talk(client: Client) -> list[str]:
        app, _ = linked(client)
        link = asyncio.Queue[str]()

        async def post(name: str, args: Mapping[str, object], id_: str) -> Raw:
            answer: Raw = await app.post(name, args, id_)
            revs.append(answer["rev"])
            return answer

        async def say(reply: Mapping[str, object]) -> None:
            link.put_nowait(json.dumps(reply, sort_keys=True))

        session = Commands(post, say, lambda: 0, lambda _: True)
        session.allow(["skip"])
        said: list[str] = []
        for id_ in "abcabc":
            session.take(SKIP | {"id": id_})
            said.append(await link.get())
        await app.close()
        return said

    said = served((keeper, contract(registry)), by_token, talk)
    cut = huge[: int(CUT_TEXT_LETTERS)]
    shown = [
        {"ok": True, "data": {"ref": "mock:one", "title": cut}},
        error("queue.play_failed", title=cut),
        {"ok": True, "data": {"ref": "mock:two", "title": fits}},
    ]
    due = [
        json.dumps({"type": "reply", "id": id_, "rev": rev, **each}, sort_keys=True)
        for id_, rev, each in zip("abc", revs, shown, strict=True)
    ]
    same = [each == one for each, one in zip(said, due * 2, strict=True)]
    assert same == [True] * 6
