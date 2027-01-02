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

from ritmelli.kernel import message
from ritmelli.kernel.codec import bad_argument, encode
from ritmelli.ports.session import commands
from ritmelli.ports.session.commands import Broken, Commands
from ritmelli.ports.session.relay_test import FROM_SERVER, SHARED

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

    def __init__(self, name: str, requests: int, others: int, kept: int) -> None:
        self.steps = [name]
        self.most = requests, others, kept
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
        self.taken = 0
        self.tasks = WeakSet[Any]()
        self.open = asyncio.Event()
        self.open.set()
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
        await self.open.wait()
        if len(self.link) % 2:
            raise ConnectionResetError

    def allows(self, name: str) -> bool:
        self.pace.append(name)
        return self.passes

    def rule(self, id_: str, name: str) -> str:
        asks, (requests, others, kept) = name == "request", self.most
        alike = [each for each in self.running.values() if (each == "request") == asks]
        rules = {
            "still running": id_ in self.running,
            "sent again": id_ in self.replied,
            "far too many": len(self.replied) >= kept,
            "session.not_offered": name not in self.offered,
            "session.too_many": len(alike) >= (requests if asks else others),
            "past the pace": not self.passes,
            "runs": True,
        }
        return next(rule for rule, holds in rules.items() if holds)

    def comes(self, id_: str, name: str, args: Raw, /) -> str:
        rule, asked = self.rule(id_, name), json.dumps([name, args, id_])
        self.steps.append(f"{name} {id_[:9]}: {rule}")
        with pytest.raises(Broken) if rule == "far too many" else nullcontext():
            self.commands.take(SKIP | {"id": id_, "name": name, "args": args})
        if rule in ("past the pace", "runs"):
            self.due[2].append(name)
        if rule == "runs":
            self.running[id_] = name
            self.due[0].append(asked)
        elif rule == "sent again":
            self.due[1].append(self.replied[id_][1])
        elif rule not in ("still running", "far too many"):
            key = "session.too_many" if rule == "past the pace" else rule
            self.replies(id_, error(key))
        return rule

    def replies(self, id_: str, said: Raw, /) -> None:
        whole = {"type": "reply", "id": id_, "rev": self.rev, **said}
        self.replied[id_] = self.at, json.dumps(whole, sort_keys=True)
        self.due[1].append(self.replied[id_][1])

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
        elif now < 0.7 and self.open.is_set():
            self.open.clear()
            self.taken = len(self.link)
        elif now < 0.7:
            self.open.set()
        elif now < 0.9:
            await self.moves(draw.choice((1, 60, 179, 180)))
            self.passes = draw.random() < 0.8
            self.offers(*draw.choice((OFFERED, OFFERED[1:], ("mute", "skip"))))

    async def closes(self) -> None:
        closing = asyncio.create_task(self.commands.close())
        await asyncio.sleep(0)
        for each in (BROKEN[0], SKIP, *(SKIP | {"id": id_} for id_ in self.replied)):
            self.commands.take(each)
        await closing
        assert len(asyncio.all_tasks()) == 1, f"{self.steps[0]}: {self.steps[-5:]}"
        self.running.clear()
        self.open.set()
        await self.checked()

    async def checked(self) -> None:
        for _ in range(10):
            await asyncio.sleep(0)
        said = f"{self.steps[0]}, step {len(self.steps)}, the last: {self.steps[-5:]}"
        app, link, pace = self.due
        same = self.app == app, self.link == link, self.pace == pace
        assert same == (True, True, True), said
        held = 0 if self.open.is_set() else len(self.link) - self.taken
        alive = len(self.running) + held
        assert len(asyncio.all_tasks()) - 1 == len(self.tasks) == alive, said


def test_in_any_order_what_runs_and_what_goes_out_is_what_the_rules_say(
    monkeypatch: pytest.MonkeyPatch, recorded: list[Raw]
) -> None:
    monkeypatch.setattr(commands, "REQUESTS_AT_ONCE", 2)
    monkeypatch.setattr(commands, "OTHERS_AT_ONCE", 3)
    monkeypatch.setattr(commands, "MOST_KEPT", 20)
    draw, decided = Random(SEED), Counter[str]()

    async def drawn(n: int) -> None:
        session, ids = Session(f"seed {SEED}, session {n}", 2, 3, 20), ["early"]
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
    assert len(decided) == 8
    assert min(decided.values()) > 50, decided
    told = {(each["fault"]["type"], each["opens"]) for each in recorded}
    opened = {(each, True) for each in ("TimeoutError", "RuntimeError", "KeyError")}
    assert told == opened | {(each.__name__, False) for each in GONE}
    assert {each["where"] for each in recorded} == {*OFFERED, "mute"}


def test_minutes_later_a_command_sent_again_gets_its_first_reply() -> None:
    async def said() -> None:
        session = Session("minutes later", 4, 8, 20_000)
        session.offers(*OFFERED)
        for n, id_ in enumerate("abcdeABCDEFGHI"):
            session.comes(id_, "request" if n < 5 else "volume", {})
        for n in range(600):
            await session.checked()
            await session.ends(next(iter(session.running)), *ANSWERS[2])
            session.comes(f"ran{n}", "volume", {})
        for n in range(20_000 - len(session.replied)):
            session.comes(f"mute{n}", "mute", {})
        ids = [*session.replied]
        session.comes("new", "skip", {})
        await session.moves(179)
        for id_ in ids:
            session.comes(id_, "skip", {})
        await session.moves(1)
        session.comes("a", "request", {})
        await session.checked()

    asyncio.run(said())
