import asyncio
import weakref
from collections.abc import Iterator, Mapping
from itertools import count
from typing import Any

import pytest
from aiohttp import ServerDisconnectedError

from ritmelli.ports.session.commands import COMMAND_BURST, Broken, Commands

REMOTE = "duck pause play play_queued previous request resume skip volume".split()
DONE = {"ok": True, "rev": 11, "data": None}
SECRET = "OSError: C:\\Users\\alguem\\Music"


def command(id_: object, name: object, args: object, /) -> dict[str, object]:
    return {"type": "command", "id": id_, "name": name, "args": args}


def reply(id_: str, said: Mapping[str, Any], /) -> dict[str, Any]:
    return {"type": "reply", "id": id_, **said}


def refused(key: str, rev: int, **params: str) -> dict[str, Any]:
    return {"ok": False, "rev": rev, "error": {"key": key, "params": params}}


class Child:
    """What the child gives to its commands: the app, the link, a rev and a clock."""

    def __init__(self, runner: asyncio.Runner) -> None:
        self.run = runner.run
        self.now, self.rev, self.linked = 0.0, 7, True
        self.answers: dict[str, Mapping[str, object] | Exception] = {}
        self.held: set[str] = set()
        self.released = asyncio.Event()
        self.asked: list[tuple[str, Mapping[str, object], str]] = []
        self.tasks: list[weakref.ref[asyncio.Task[Any] | None]] = []
        self.said: list[Mapping[str, Any]] = []
        self.ids = count(1)
        self.commands = Commands(
            self.post, self.say, lambda: self.rev, lambda: self.now
        )
        self.commands.allow(REMOTE)

    async def post(
        self, name: str, args: Mapping[str, object], id_: str
    ) -> Mapping[str, object]:
        self.asked.append((name, args, id_))
        self.tasks.append(weakref.ref(asyncio.current_task()))
        if name in self.held:
            await self.released.wait()
        answer = self.answers.get(name, DONE)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def say(self, message: Mapping[str, object]) -> None:
        if not self.linked:
            raise ConnectionResetError
        self.said.append(message)

    async def settled(self) -> None:
        for _ in range(4):
            await asyncio.sleep(0)

    def release(self) -> None:
        self.released.set()
        self.run(self.settled())

    def take(self, id_: str, name: str, **args: object) -> None:
        async def taken() -> None:
            self.commands.take(command(id_, name, args))
            await self.settled()

        self.run(taken())

    def each(self, *names: str) -> list[str]:
        """Sends one command after the other, and gives how each one was answered."""
        before = len(self.said)
        for name in names:
            self.take(f"n{next(self.ids)}", name)
        since = self.said[before:]
        return ["ok" if said["ok"] else said["error"]["key"] for said in since]

    def times(self, name: str) -> int:
        return [asked for asked, _, _ in self.asked].count(name)


@pytest.fixture
def child() -> Iterator[Child]:
    with asyncio.Runner() as runner:
        yield Child(runner)


def test_a_reply_takes_only_the_key_and_the_title_of_an_error(child: Child) -> None:
    data = {"outcome": "playing_now", "title": "Three", "position": None}
    child.answers = {
        "request": {"ok": True, "rev": 11, "data": data},
        "skip": refused("queue.play_failed", 12, title="Four", detail=SECRET),
        "pause": refused("kernel.effect_failed", 13, detail=SECRET),
    }
    child.take("a1", "request", text="three", mode="now")
    child.take("a2", "skip")
    child.take("a3", "pause")
    assert child.asked[0] == ("request", {"text": "three", "mode": "now"}, "a1")
    assert child.said == [
        reply("a1", {"ok": True, "rev": 11, "data": data}),
        reply("a2", refused("queue.play_failed", 12, title="Four")),
        reply("a3", refused("kernel.effect_failed", 13)),
    ]


def test_a_name_the_app_does_not_offer_now_is_refused(child: Child) -> None:
    child.take("a1", "stop")
    child.rev = 8
    child.take("a2", "../events")
    child.commands.allow(["stop"])
    child.take("a1", "stop")
    assert child.each("stop", "skip") == ["ok", "session.not_offered"]
    child.commands = Commands(child.post, child.say, lambda: 0, lambda: 0.0)
    assert child.each("stop") == ["session.not_offered"]
    first = reply("a1", refused("session.not_offered", 7))
    other = reply("a2", refused("session.not_offered", 8))
    assert child.said[:3] == [first, other, first]
    assert [name for name, _, _ in child.asked] == ["stop"]


def test_a_command_of_another_form_breaks_the_protocol(child: Child) -> None:
    ids = ("", "../a1", "a?", "a1\n", "a" * 65, 1)
    bad = [command("a1", None, {}), command("a1", "skip", [])]
    for each in [*bad, *(command(id_, "skip", {}) for id_ in ids)]:
        with pytest.raises(Broken):
            child.commands.take(each)
    longest = "Mm5_-".ljust(64, "z")
    child.take(longest, "skip")
    assert child.said == [reply(longest, DONE)]


def test_a_command_sent_again_runs_once_and_gets_its_reply(child: Child) -> None:
    child.held = {"skip"}
    child.take("a1", "skip")
    for _ in range(64):
        child.now += 0.2
        assert child.each("pause") == ["ok"]
    child.take("a1", "skip")
    child.release()
    assert child.said[64:] == [reply("a1", DONE)]
    failed = refused("queue.play_failed", 12, title="Four")
    child.answers["previous"] = failed
    child.linked = False
    child.take("a2", "previous")
    child.each(*["pause"] * int(COMMAND_BURST))
    child.linked = True
    assert child.each("pause") == ["session.too_many"]
    for _ in range(2):
        child.take("a2", "previous")
    assert child.said[66:] == [reply("a2", failed)] * 2
    assert (child.times("skip"), child.times("previous")) == (1, 1)


def test_a_command_the_app_did_not_answer_is_said_and_told(
    child: Child, recorded: list[dict[str, Any]]
) -> None:
    child.answers = {
        "pause": ServerDisconnectedError(SECRET),
        "volume": TimeoutError(SECRET),
        "duck": {},
    }
    for name in [*child.answers] * 2:
        child.take(name, name)
    away = refused("session.app_away", 7)
    assert child.said == [reply(name, away) for name in child.answers] * 2
    assert len(child.asked) == 3
    told = [(each["where"], each["opens"]) for each in recorded]
    assert told == [("pause", False), ("volume", False), ("duck", True)]


def test_a_close_cancels_what_runs_and_leaves_no_task(child: Child) -> None:
    child.held = {"skip"}
    assert child.each("pause", "skip") == ["ok"]
    assert [task() is None for task in child.tasks] == [True, False]
    child.run(child.commands.close())
    assert [task() is None for task in child.tasks] == [True, True]
    child.release()
    assert len(child.said) == 1
