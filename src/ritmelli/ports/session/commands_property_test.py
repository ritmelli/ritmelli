import asyncio
import random
from collections import Counter
from collections.abc import Callable
from copy import deepcopy
from typing import Any
from unittest.mock import Mock, call
from weakref import WeakSet

import pytest

from ritmelli.ports.session.commands import Broken, Commands
from ritmelli.ports.session.commands_test import AWAY, error, reply
from ritmelli.ports.session.commands_test import heard as heard

SEED = 4821
IDS = [form.format(n) for n in range(300) for form in ("{}", "a_{:->62}", "A_{:->62}")]
OTHERS = "duck move pause play play_queued previous remove resume skip volume".split()
NAMES = (*["request"] * 4, *OTHERS, "../play")
VALUES: Any = (None, False, True, 0, 0.43, "", " três É ", [{}, 1], {"a": []})
ARGS = [(key, value) for key in "level mode qid text to".split() for value in VALUES]
CHANGES: dict[str, tuple[Any, ...]] = {
    "link": ("takes", "holds", "drops"),
    "offered": ((), NAMES[:-1], NAMES[:-1], NAMES[1::2], OTHERS[4:]),
    "passes": (True, True, False),
    "rev": (0, 101, 102),
}
KINDS = (*["take"] * 9, *["end"] * 3, "torn", *CHANGES)


class Session:
    """A fake app, a fake link, and what the rules say that each one gets. All that ran
    and all that was refused stay in two lists, and a command reads the end of both."""

    def __init__(self, seed: int, answers: list[Any]) -> None:
        self.draw, self.answers = random.Random(seed), answers
        self.now = now = {kind: values[0] for kind, values in CHANGES.items()}
        self.got = got = Mock()
        self.commands = Commands(self.post, self.say, lambda: now["rev"], got.allows)
        self.newest = self.waiting = 0
        self.running: dict[str, str] = {}
        self.ending: dict[str, Any] = {}
        self.ran: list[dict[str, Any]] = []
        self.refused: list[dict[str, Any]] = []
        self.expected: list[Any] = []
        self.ended = WeakSet[Any]()

    async def until(self, free: Callable[[], bool]) -> None:
        """It takes some turns of the loop more to end, also when it is cancelled."""
        try:
            while not free():
                await asyncio.sleep(0)
        finally:
            for _ in range(self.draw.choice((0, 0, 1, 2, 30))):
                await asyncio.sleep(0)

    async def post(self, name: str, args: object, id_: str) -> Any:
        self.got.asked(name, args, id_)
        await self.until(lambda: id_ in self.ending)
        answer, part = self.ending.pop(id_)
        rev = self.now["rev"] if part == AWAY else answer["rev"]
        self.ran.append(reply(id_, rev, part))
        self.expected.append(call.said(self.ran[-1]))
        del self.running[id_]
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def say(self, reply: object) -> None:
        self.got.said(reply)
        self.waiting += 1
        await self.until(lambda: self.now["link"] != "holds")
        self.waiting -= 1
        if self.now["link"] == "drops":
            raise ConnectionResetError
        self.ended.add(asyncio.current_task())

    def step(self) -> tuple[str, object]:
        kind = self.draw.choice(KINDS)
        if kind in ("take", "torn"):
            return self.take(kind == "torn")
        if kind == "end":
            id_ = self.draw.choice([*self.running, IDS[self.newest + 1]])
            self.ending[id_] = self.draw.choice(self.answers)
            return kind, (id_, self.ending[id_])
        self.now[kind] = self.draw.choice(CHANGES[kind])
        self.got.allows.return_value = self.now["passes"]
        self.commands.allow(iter(self.now["offered"]))
        return kind, self.now[kind]

    def take(self, torn: bool) -> tuple[str, object]:
        """The first rule that holds decides, and its row says what must come of it."""
        draw, now = self.draw, self.now
        self.newest += draw.random() < 0.6
        id_ = IDS[self.newest - draw.choice((0, draw.randrange(16)))]
        name, args = draw.choice(NAMES), dict(draw.sample(ARGS, draw.randrange(4)))
        message = {"type": "command", "id": id_, "name": name, "args": args, "later": 1}
        if torn:
            field = draw.choice(("id", "name", "args"))
            del message[field]
            message |= draw.choice(({}, {field: None}, {field: 7}, {field: [id_]}))
        requests = [*self.running.values()].count("request")
        others = len(self.running) - requests
        full = requests >= 2 if name == "request" else others >= 3
        kept = [*self.ran[-5:], *self.refused[-5:]]
        again = [call.said(each) for each in kept if each["id"] == id_]
        absent = reply(id_, now["rev"], error("session.not_offered"))
        many = reply(id_, now["rev"], error("session.too_many"))
        rows: tuple[tuple[str, bool, list[Any]], ...] = (
            ("torn", torn, [call.raised(Broken)]),
            ("in progress", id_ in self.running, []),
            ("again", again != [], again),
            ("not offered", name not in now["offered"], [call.said(absent)]),
            ("too many", full, [call.said(many)]),
            ("pace", not now["passes"], [call.allows(name), call.said(many)]),
            ("runs", True, [call.allows(name), call.asked(name, args, id_)]),
        )
        rule, _, calls = next(row for row in rows if row[1])
        self.expected += calls
        if rule in ("not offered", "too many", "pace"):
            self.refused.append(calls[-1].args[0])
        if rule == "runs":
            self.running[id_] = name
        try:
            self.commands.take(deepcopy(message))
        except Exception as raised:
            self.got.raised(type(raised))
        return rule, message


async def sequence(seed: int, answers: list[Any]) -> list[str]:
    """An hour goes by in each turn of the loop. An even seed closes with none alive."""
    loop, idle = asyncio.get_running_loop(), seed % 2 == 0
    loop.set_exception_handler(lambda _loop, _told: None)
    loop.time = iter(range(0, 10**9, 3600)).__next__
    session, steps = Session(seed, answers), list[tuple[str, object]]()
    while len(steps) < 150 or {not session.running, not session.waiting} != {idle}:
        steps.append(session.step())
        await session.until(lambda: True)
        where = f"seed {seed}, step {len(steps)}, after {steps[-5:]}"
        assert str([*session.got.mock_calls]) == str(session.expected), where
        alive = 1 + len(session.running) + session.waiting
        assert len(asyncio.all_tasks()) == alive, where
        assert len(session.ended) < 60, where
        session.got.reset_mock()
        session.expected.clear()
    loop.set_task_factory(asyncio.eager_task_factory)
    closing = asyncio.create_task(session.commands.close())
    session.commands.take({"id": "late", "name": "skip", "args": {}})
    await closing
    session.commands.take({})
    left = [*session.got.mock_calls, *asyncio.all_tasks()]
    assert left == [asyncio.current_task()], f"seed {seed}, closed"
    return [kind for kind, _ in steps]


def test_commands_in_any_order_bring_what_the_rules_say(
    monkeypatch: pytest.MonkeyPatch, heard: list[Any]
) -> None:
    monkeypatch.setattr("ritmelli.ports.session.commands.REQUESTS_AT_ONCE", 2)
    monkeypatch.setattr("ritmelli.ports.session.commands.OTHERS_AT_ONCE", 3)
    monkeypatch.setattr("ritmelli.ports.session.commands.REPLIES_KEPT", 5)
    decided = Counter[str]()
    for seed in range(SEED, SEED + 40):
        decided.update(asyncio.run(sequence(seed, heard)))
    assert len(decided) == 12
    assert min(decided.values()) > 50, decided
