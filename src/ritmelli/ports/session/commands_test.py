import asyncio
from collections.abc import Iterator, Mapping
from itertools import count
from typing import Any
from weakref import WeakSet

import pytest
from aiohttp import ServerDisconnectedError

from ritmelli.ports.session.commands import Broken, Commands

REMOTE = "duck pause previous request skip volume".split()
DONE = {"ok": True, "rev": 11, "data": None}
SECRET = "OSError: C:\\Users\\alguem\\Music"


def command(id_: object, name: object, args: object, /) -> dict[str, object]:
    return {"type": "command", "id": id_, "name": name, "args": args}


def reply(id_: str, said: Mapping[str, Any], /) -> dict[str, Any]:
    return {"type": "reply", "id": id_, **said}


def refused(key: str, rev: int, **params: str) -> dict[str, Any]:
    return {"ok": False, "rev": rev, "error": {"key": key, "params": params}}


class Child:
    """What the commands get: a link, a rev, a pace and an app slow to cancel."""

    def __init__(self, runner: asyncio.Runner) -> None:
        self.run, self.loop = runner.run, runner.get_loop()
        self.rev, self.linked, self.allowed = 7, True, True
        self.answers: dict[str, Mapping[str, object] | Exception] = {}
        self.held: set[str] = set()
        self.released, self.drains = asyncio.Event(), asyncio.Event()
        self.drains.set()
        self.asked: list[tuple[str, Mapping[str, object], str]] = []
        self.paced: list[str] = []
        self.tasks = WeakSet[asyncio.Task[Any] | None]()
        self.said: list[Mapping[str, Any]] = []
        self.ids = count(1)
        self.commands = Commands(self.post, self.say, lambda: self.rev, self.allows)
        self.commands.allow(REMOTE)

    def allows(self, name: str) -> bool:
        self.paced.append(name)
        return self.allowed

    async def post(
        self, name: str, args: Mapping[str, object], id_: str
    ) -> Mapping[str, object]:
        self.asked.append((name, args, id_))
        self.tasks.add(asyncio.current_task())
        if name in self.held:
            await asyncio.gather(self.released.wait())
        answer = self.answers.get(name, DONE)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def say(self, message: Mapping[str, object]) -> None:
        self.tasks.add(asyncio.current_task())
        await self.drains.wait()
        if not self.linked:
            raise ConnectionResetError
        self.said.append(message)

    def set(self, event: asyncio.Event) -> None:
        event.set()
        self.together()

    def together(self, *messages: Mapping[str, object]) -> None:
        """Takes them in one turn of the loop, as when they come in one packet."""

        async def taken() -> None:
            for message in messages:
                self.commands.take(message)
            for _ in range(4):
                await asyncio.sleep(0)

        self.run(taken())

    def take(self, id_: str, name: str, **args: object) -> None:
        self.together(command(id_, name, args))

    def each(self, *names: str) -> list[str]:
        """Sends one command after the other, and gives how each one was answered."""
        before = len(self.said)
        for name in names:
            self.take(f"n{next(self.ids)}", name)
        since = self.said[before:]
        return ["ok" if said["ok"] else said["error"]["key"] for said in since]

    def ran(self) -> list[str]:
        return [name for name, _, _ in self.asked]


@pytest.fixture
def child() -> Iterator[Child]:
    with asyncio.Runner() as runner:
        yield Child(runner)


def test_a_reply_takes_only_the_key_and_the_title_of_an_error(child: Child) -> None:
    data = {"outcome": "playing_now", "title": "Three", "position": None}
    done = {"ok": True, "rev": 11, "data": data}
    failed = refused("queue.play_failed", 12, title="Four", detail=SECRET)
    broken = refused("kernel.effect_failed", 13, detail=SECRET)
    failed["error"]["text"] = broken["error"]["text"] = SECRET
    child.answers = {"request": done, "skip": failed, "pause": broken}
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
    child.commands.allow(iter(["stop"]))
    child.together(*[command("a1", "stop", {})] * 2)
    assert child.each("skip", "stop") == ["session.not_offered", "ok"]
    child.commands = Commands(child.post, child.say, lambda: 0, child.allows)
    assert child.each("stop") == ["session.not_offered"]
    first = reply("a1", refused("session.not_offered", 7))
    other = reply("a2", refused("session.not_offered", 8))
    assert child.said[:4] == [first, other, first, first]
    assert child.ran() == ["stop"]


def test_a_command_of_another_form_breaks_the_protocol(child: Child) -> None:
    ids = ("", "../a1", "a?", "aé", "a1\n", "a" * 65, 1)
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
    assert child.each(*["pause"] * 64) == ["ok"] * 64
    child.take("a1", "skip")
    child.set(child.released)
    assert child.said[64:] == [reply("a1", DONE)]
    child.answers["previous"] = refused("kernel.not_implemented", 12, name="previous")
    child.linked = False
    child.take("a2", "previous")
    child.linked, child.allowed = True, False
    child.together(*[command("a2", "previous", {})] * 2)
    assert child.said[65:] == [reply("a2", refused("kernel.not_implemented", 12))] * 2
    assert child.paced == child.ran() == ["skip", *["pause"] * 64, "previous"]


def test_a_command_the_app_did_not_answer_is_said_and_told(
    child: Child, recorded: list[dict[str, Any]]
) -> None:
    child.answers = {
        "pause": ServerDisconnectedError(SECRET),
        "volume": OSError(SECRET),
        "duck": {},
    }
    for name in child.answers:
        child.take(f"{name}-1", name)
    away = refused("session.app_away", 7)
    assert child.said == [reply(f"{name}-1", away) for name in child.answers]
    told = [(each["where"], each["opens"]) for each in recorded]
    assert told == [("pause", False), ("volume", False), ("duck", True)]


def test_a_close_leaves_no_task_and_nothing_runs_from_then_on(child: Child) -> None:
    child.held = {"skip"}
    child.take("a1", "skip")
    child.drains.clear()
    child.take("a2", "pause")
    closing = child.loop.create_task(child.commands.close())
    child.loop.call_soon(child.commands.take, command("a3", "skip", {}))
    child.loop.run_until_complete(closing)
    assert len(child.tasks) == 0
    child.together({}, command("a4", "skip", {}))
    assert (child.ran(), child.said) == (["skip", "pause"], [])
