import asyncio
import gc
import random
from collections import Counter
from collections.abc import Callable
from copy import deepcopy
from typing import Any
from unittest.mock import Mock, call, patch
from weakref import WeakSet

import pytest
from aiohttp import ClientConnectionResetError

from ritmelli.ports.session.commands import Broken, Clogged, Commands
from ritmelli.ports.session.commands_test import AWAY, VALUES, error, reply
from ritmelli.ports.session.commands_test import heard as heard

SEED = 4821
IDS = [form.format(n) for n in range(300) for form in ("{}", "a_{:->62}", "A_{:->62}")]
OTHERS = "duck move pause play play_queued previous remove resume skip volume".split()
OFFERED = (*["request"] * 4, *OTHERS, "play_test_tone")
NEVER_OFFERED = ("../play", "SKIP", "skip ", "skip\n", "")
ARGS = [(k, v) for k in "exact_title id level mode qid text to".split() for v in VALUES]
CHANGES: dict[str, tuple[Any, ...]] = {
    "link": ("takes", "holds", "drops"),
    "offered": ((), OFFERED, OFFERED, OFFERED[1::2], OTHERS[4:]),
    "passes": (True, True, False),
    "rev": (0, 101, 102),
}
KINDS = (*["take"] * 9, *["end"] * 3, "torn", *CHANGES)
GONE = (ConnectionError, ClientConnectionResetError, asyncio.CancelledError, Exception)
HOURS = iter(range(0, 10**12, 3600)).__next__


class Session:
    """A fake app, a fake link, and what the rules say that each one gets."""

    def __init__(
        self, seed: int, kept: int, most: int, alone: int, answers: list[Any]
    ) -> None:
        self.draw, self.kept, self.answers = random.Random(seed), kept, answers
        self.most, self.kinds = most, (*KINDS, *["one"] * alone)
        self.now = now = {kind: values[0] for kind, values in CHANGES.items()}
        self.got = got = Mock()
        self.commands = Commands(self.post, self.say, lambda: now["rev"], got.allows)
        self.newest = 0
        self.waiting: list[asyncio.Future[Any]] = []
        self.running: dict[str, str] = {}
        self.ending: dict[str, Any] = {}
        self.ran: list[dict[str, Any]] = []
        self.refused: list[dict[str, Any]] = []
        self.expected: list[Any] = []
        self.owed: list[str] = []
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
        """The link ends one reply alone when `one` says how, or all those it holds.
        asyncio owes an error from the next turn on, when no close reads its task."""
        self.got.said(reply)
        self.waiting.append(one := asyncio.Future[Any]())
        await self.until(lambda: one.done() or self.now["link"] != "holds")
        self.waiting.remove(one)
        drop = ConnectionResetError if self.now["link"] == "drops" else None
        if how := one.result() if one.done() else drop:
            if how is not asyncio.CancelledError:
                asyncio.get_running_loop().call_soon(self.owed.append, repr(how()))
            raise how
        self.ended.add(asyncio.current_task())

    def step(self) -> tuple[str, object]:
        kind = self.draw.choice(self.kinds)
        if kind in ("take", "torn"):
            return self.take(kind == "torn")
        if kind == "end":
            id_ = self.draw.choice([*self.running, IDS[self.newest + 1]])
            self.ending[id_] = self.draw.choice(self.answers)
            return kind, (id_, self.ending[id_])
        if kind == "one":
            held = [each for each in self.waiting if not each.done()]
            if not held:
                return "none waits", None
            how = self.draw.choice((None, None, *GONE))
            self.draw.choice(held).set_result(how)
            return kind, how
        self.now[kind] = self.draw.choice(CHANGES[kind])
        self.got.allows.return_value = self.now["passes"]
        self.commands.allow(iter(self.now["offered"]))
        return kind, self.now[kind]

    def take(self, torn: bool) -> tuple[str, object]:
        """The first rule that holds decides, and its row says what must come of it."""
        draw, now = self.draw, self.now
        self.newest += draw.random() < 0.6
        id_ = IDS[self.newest - draw.choice((0, draw.randrange(16)))]
        name = draw.choice(OFFERED + NEVER_OFFERED)
        args = dict(draw.sample(ARGS, draw.randrange(9)))
        message = {"type": "command", "id": id_, "name": name, "args": args, "later": 1}
        if torn:
            field, own = draw.choice((("id", "{}"), ("name", True), ("args", "{}")))
            del message[field]
            values: Any = (None, 0, 7, [], [id_], own)
            message |= draw.choice([{}, *({field: v} for v in values)])
        requests = [*self.running.values()].count("request")
        full = requests >= 2 if name == "request" else len(self.running) - requests >= 3
        kept = [*self.ran[::-1][: self.kept], *self.refused[::-1][: self.kept]]
        again = [call.said(each) for each in kept if each["id"] == id_]
        absent = reply(id_, now["rev"], error("session.not_offered"))
        many = reply(id_, now["rev"], error("session.too_many"))
        rows: tuple[tuple[str, bool, list[Any]], ...] = (
            ("torn", torn, [call.raised(Broken)]),
            ("in progress", id_ in self.running, []),
            ("clogged", len(self.waiting) >= self.most, [call.raised(Clogged)]),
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
        given = deepcopy(message)
        try:
            self.commands.take(given)
        except Exception as raised:
            self.got.raised(type(raised))
        assert str(given) == str(message)
        return rule, message


async def sequence(
    seed: int, kept: int, most: int, alone: int, answers: list[Any], told: list[str]
) -> tuple[list[str], list[str]]:
    """An hour goes by in each turn of the loop. An even seed closes with none alive.
    It gives the kind of each step, and the errors of replies that asyncio owes."""
    loop, idle = asyncio.get_running_loop(), seed % 2 == 0
    loop.set_exception_handler(lambda _, why: told.append(repr(why.get("exception"))))
    session = Session(seed, kept, most, alone, answers)
    steps = list[tuple[str, object]]()
    while len(steps) < 150 or {not session.running, not session.waiting} != {idle}:
        steps.append(session.step())
        await session.until(lambda: True)
        where = f"seed {seed}, step {len(steps)}, after {steps[:-6:-1]}"[:3000]
        assert str([*session.got.mock_calls]) == str(session.expected), where
        alive = 1 + len(session.running) + len(session.waiting)
        assert len(asyncio.all_tasks()) == alive, where
        assert len(session.ended) < 60, where
        session.got.reset_mock()
        session.expected.clear()
    session.ending |= dict.fromkeys(session.running, answers[0])
    owed = [*session.owed]
    closing = asyncio.Task(session.commands.close(), loop=loop, eager_start=True)
    session.commands.take({"id": "late", "name": "skip", "args": {}})
    await asyncio.wait_for(asyncio.gather(closing, asyncio.sleep(0)), 10**7)
    session.commands.take({})
    left = [*session.got.mock_calls, *session.ended, *asyncio.all_tasks()]
    assert left == [asyncio.current_task()], f"seed {seed}, closed"
    return [kind for kind, _ in steps], owed


@pytest.mark.parametrize(("most", "alone", "kinds"), [(1000, 0, 13), (3, 4, 19)])
@patch.multiple("time", monotonic=HOURS, time=HOURS)
@patch.multiple("ritmelli.ports.session.commands", REQUESTS_AT_ONCE=2, OTHERS_AT_ONCE=3)
def test_commands_in_any_order_bring_what_the_rules_say(
    heard: list[Any], most: int, alone: int, kinds: int
) -> None:
    """No sequence of the first ones fills the link. The others fill it many times.
    Some tasks end in a cycle, and asyncio tells their errors once it is collected."""
    decided, owed, told = Counter[str](), Counter[str](), list[str]()
    for seed, kept in zip(range(SEED, SEED + 40), [0, 5, 5, 5, 5] * 8, strict=True):
        with patch.multiple(
            "ritmelli.ports.session.commands", REPLIES_KEPT=kept, REPLIES_WAITING=most
        ):
            ran = asyncio.run(sequence(seed, kept, most, alone, heard, told))
        decided.update(ran[0] + ran[1])
        owed.update(ran[1])
    gc.collect()
    assert Counter(told) == owed
    assert [n > 50 for n in decided.values()] == [True] * kinds, decided
