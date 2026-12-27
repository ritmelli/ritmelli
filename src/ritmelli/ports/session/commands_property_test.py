import asyncio
import random
from collections import Counter
from collections.abc import Callable
from copy import deepcopy
from typing import Any
from unittest.mock import Mock, call, patch
from weakref import WeakSet

from ritmelli.ports.session.commands import Broken, Commands
from ritmelli.ports.session.commands_test import AWAY, JSON, error, reply
from ritmelli.ports.session.commands_test import heard as heard

IDS = [form.format(n) for n in range(300) for form in ("{}", "a_{:->62}", "A_{:->62}")]
OTHERS = "duck move pause play play_queued previous remove resume skip volume".split()
OFFERED = (*["request"] * 4, *OTHERS, "play_test_tone", "warm_up") * 3
NEVER_OFFERED = ("../play", "SKIP", " skip", "", *("skip" + c for c in " \n\0/"))
NAMES = (*OFFERED, *NEVER_OFFERED, "warm-up", "skip?a", "%73kip")
ARGS = [(k, v) for k in "T exact_title id level mode qid text to".split() for v in JSON]
ARGS.extend([("db", 9.0), ("ms", -9)])
ONE: dict[str, dict[str, object]] = {"request": {"text": "three", "another": True}}
ONE.update(volume={"step": "down"}, previous={"track": True})
ONE["play"] = {"id": "r1", "start": 2, "resume": True, "repeat": True, "on_top": False}
TWO: dict[str, dict[str, object]] = {"request": {"text": "three", "mode": "queue"}}
TWO["play"] = {"id": "r2", "on_top": False, "repeat": False}
CASES = {1: ONE, 2: TWO, 3: {"play": ONE["play"] | {"resume": False, "on_top": True}}}
CHANGES: dict[str, tuple[Any, ...]] = {"link": ("takes", "holds", "drops")}
CHANGES["offered"] = ((), OFFERED, OFFERED, OFFERED[1:15:2], OTHERS[4:])
CHANGES.update(fits=(True, True, False), rev=(0, 101, 102))
STEPS = (*["take"] * 9, *["end"] * 3, *["torn"] * 2, *CHANGES)
HOURS = iter(range(0, 10**12, 3600)).__next__


class Session:
    def __init__(self, seed: int, kept: int, answers: list[Any]) -> None:
        self.draw, self.kept, self.answers = random.Random(seed), kept, answers
        self.now = now = {kind: values[0] for kind, values in CHANGES.items()}
        self.got = got = Mock(allows=Mock(side_effect=iter(lambda: now["fits"], None)))
        self.commands = Commands(self.post, self.say, lambda: now["rev"], got.allows)
        self.newest = self.waiting = 0
        self.running, self.ending = dict[str, str](), dict[str, Any]()
        self.ran, self.refused = list[dict[str, Any]](), list[dict[str, Any]]()
        self.expected, self.ended = list[Any](), WeakSet[Any]()

    async def until(self, free: Callable[[], bool]) -> None:
        """It takes some turns of the loop more to end, also when it is cancelled."""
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
        answer, part = self.ending.pop(id_)
        rev = self.now["rev"] if part == AWAY else answer["rev"]
        self.ran.append(reply(id_, rev, part))
        self.expected.append(call.said(self.ran[-1]))
        del self.running[id_]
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

    def step(self) -> tuple[str, object]:
        if (kind := self.draw.choice(STEPS)) in ("take", "torn"):
            return self.take(kind == "torn")
        if kind == "end":
            id_ = self.draw.choice([*self.running, IDS[self.newest + 1]])
            self.ending[id_] = self.draw.choice(self.answers)
            return kind, (id_, self.ending[id_])
        self.now[kind] = self.draw.choice(CHANGES[kind])
        self.commands.allow(iter(self.now["offered"]))
        return kind, self.now[kind]

    def take(self, torn: bool) -> tuple[str, object]:
        """The first rule that holds decides, and its row says what must come of it."""
        draw, now = self.draw, self.now
        self.newest += draw.random() < 0.6
        id_ = IDS[self.newest - draw.choice((0, draw.randrange(16)))]
        name, args = draw.choice(NAMES), dict(draw.sample(ARGS, draw.randrange(16)))
        args = args if torn else CASES.get(len(args), {}).get(name, args)
        message = {"type": "command", "id": id_, "name": name, "args": args, "later": 1}
        if torn:
            field, *own = draw.choice((("id", "{}", "abc."), ("name",), ("args", "{}")))
            fits = type(message.pop(field))
            wrong = [v for v in (*JSON, 7, 0.0, [], [id_]) if type(v) is not fits]
            message |= draw.choice([{}, *({field: v} for v in (*wrong, *own))])
        requests = [*self.running.values()].count("request")
        full = requests >= 2 if name == "request" else len(self.running) - requests >= 3
        kept = [*self.ran[::-1][: self.kept], *self.refused[::-1][: self.kept]]
        again = [call.said(each) for each in kept if each["id"] == id_]
        absent = reply(id_, now["rev"], error("session.not_offered"))
        many = reply(id_, now["rev"], error("session.too_many"))
        rows: tuple[tuple[str, bool, list[Any]], ...] = (
            ("torn", torn, [call.raised(Broken, (), True)]),
            ("in progress", id_ in self.running, []),
            ("again", again != [], again),
            ("not offered", name not in now["offered"], [call.said(absent)]),
            ("too many", full, [call.said(many)]),
            ("pace", not now["fits"], [call.allows(name), call.said(many)]),
            ("runs", True, [call.allows(name), call.asked(name, args, id_)]),
        )
        rule, _, calls = next(row for row in rows if row[1])
        self.expected += calls
        if rule in ("not offered", "too many", "pace"):
            self.refused.append(calls[-1].args[0])
        given = deepcopy(message)
        try:
            self.commands.take(given)
        except Exception as raised:
            self.got.raised(type(raised), raised.args, isinstance(raised, ValueError))
        assert str(given) == str(message)
        return rule, message


async def sequence(seed: int, kept: int, answers: list[Any]) -> list[str]:
    """An hour goes by in each turn of the loop. Four seeds in a row close four ways."""
    loop, idle = asyncio.get_running_loop(), (seed % 2 == 0, seed % 4 < 2)
    broke = {"ConnectionResetError()"}
    loop.set_exception_handler(lambda _, told: broke.add(repr(told.get("exception"))))
    session, steps = Session(seed, kept, answers), list[tuple[str, object]]()
    while len(steps) < 150 or (not session.running, not session.waiting) != idle:
        steps.append(session.step())
        await session.until(lambda: True)
        where = f"seed {seed}, step {len(steps)}, after {steps[:-6:-1]}"[:3000]
        assert str([*session.got.mock_calls]) == str(session.expected), where
        alive = 1 + len(session.running) + session.waiting
        assert len(asyncio.all_tasks()) == alive, where
        assert len(session.ended) < 60, where
        session.got.reset_mock()
        session.expected.clear()
    session.ending |= dict.fromkeys(session.running, answers[0])
    closing = asyncio.Task(session.commands.close(), loop=loop, eager_start=True)
    session.commands.take({"id": "late", "name": "skip", "args": {}})
    await asyncio.wait_for(asyncio.gather(closing, asyncio.sleep(0)), 10**7)
    any(map(session.commands.take, [{}, *session.ran, *session.refused]))
    left = [*session.got.mock_calls, *session.ended, *asyncio.all_tasks()]
    assert (left, len(broke)) == ([asyncio.current_task()], 1), f"seed {seed}, {broke}"
    await session.commands.close()
    return [kind for kind, _ in steps]


@patch.multiple("time", monotonic=HOURS, time=HOURS, perf_counter=HOURS)
@patch.multiple("ritmelli.ports.session.commands", REQUESTS_AT_ONCE=2, OTHERS_AT_ONCE=3)
def test_commands_in_any_order_bring_what_the_rules_say(heard: list[Any]) -> None:
    decided = Counter[str]()
    for seed, kept in zip(range(4821, 4861), [0, 5, 5, 5, 5] * 8, strict=True):
        with patch("ritmelli.ports.session.commands.REPLIES_KEPT", kept):
            decided.update(asyncio.run(sequence(seed, kept, heard)))
    assert [n > 50 for n in decided.values()] == [True] * 12, decided
