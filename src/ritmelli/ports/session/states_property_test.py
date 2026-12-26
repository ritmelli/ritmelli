import asyncio
import math
from collections import Counter
from random import Random
from unittest.mock import patch

from ritmelli.features.mix.state import MixState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.ports.session.states import STATES_PER_SECOND
from ritmelli.ports.session.states_test import (
    EARLY,
    MOST_READS,
    TICK,
    Session,
    message,
    snapshot,
)

SEED = 22
SESSIONS = 1200
TURNS = 10
APART = math.ceil(1 / STATES_PER_SECOND / TICK)
TIMES = (0, 1, 60, APART - EARLY, APART - 1, APART, 1024)
QUIET = MixState(volume=0.25)
LOUD = MixState(volume=0.75)
ONE = Entry("q1", "mock:one", "One")
LOWER = Entry("q1", "mock:one", "one")
LONG = Entry("q1", "mock:one", "x" * 100_000)
SCREENS = (
    (),
    (QUIET,),
    (LOUD,),
    (QUIET, QueueState(items=(ONE,) * 40)),
    (LOUD, QueueState(items=(ONE,) * 40)),
    (LOUD, QueueState(items=(*(ONE,) * 39, LOWER))),
    (QueueState(items=(LONG,)),),
)
RULES = (
    "different",
    "equal, skipped",
    "equal, for a caps",
    "equal, for a reply",
    "equal, for a reply that came first",
    "a newer one took its place",
    "waited for the one before",
    "cut slowly",
    "link held past the wait",
    "link held for less",
    "link lost while held",
    "link lost while one waits",
    "link broken",
    "one more thing right behind it",
)


class Rules:
    """Draws what happens to a session, and tells what goes out by its rules alone."""

    def __init__(self, draw: Random, decided: Counter[str]) -> None:
        self.draw, self.decided = draw, decided
        self.session = Session()
        self.at = self.session.at = draw.choice((0, 2**30))
        self.next_at = self.rev = self.cuts = self.breaks = self.broke = 0
        self.raw = ""
        self.screen: tuple[object, ...] = ()
        self.last: tuple[object, ...] | None = None
        self.awaited: dict[int, str] = {}
        self.caps = self.held = False
        self.linked = True
        self.running = asyncio.create_task(self._runs())

    async def _runs(self) -> None:
        try:
            await self.session.states.run()
        except ConnectionError:
            self.broke += 1

    def acts(self) -> None:
        often = [self.hears] * 6 + [self.replies] * 4 + [self.links, self.holds] * 3
        for _ in range(self.draw.choice((0, 1, 1, 2, 4))):
            self.draw.choice([*often, self.again, self.again, self.slows])()

    def hears(self) -> None:
        self.decided["a newer one took its place"] += bool(self._why())
        self.rev += self.draw.choice((0, 1, 1, 1, 90))
        if not self.raw or self.draw.random() < 0.5:
            self.screen = self.draw.choice(SCREENS)
        self.raw = snapshot(self.rev, *self.screen)
        self.session.states.heard(self.raw)
        self.decided["equal, skipped"] += not self._why()

    def replies(self) -> None:
        rev = max(0, self.rev + self.draw.choice((-9, -1, 0, 1, 1, 2, 3, 90)))
        early = " that came first" if rev > self.rev else ""
        self.awaited.setdefault(rev, f"equal, for a reply{early}")
        self.session.states.replied(rev)

    def again(self) -> None:
        self.caps = True
        self.session.states.again()

    def links(self) -> None:
        self.running.cancel()
        if self.linked:
            waits = bool(self._why()) and not self.held and self.at < self.next_at
            self.decided["link lost while held"] += self.held
            self.decided["link lost while one waits"] += waits
            self.linked = self.held = False
            return
        if self.session.link_breaks:
            self.session.link_breaks = False
            self.again()
        self.linked = True
        self.running = asyncio.create_task(self._runs())

    def holds(self) -> None:
        self.session.link_holds = not self.session.link_holds
        self.session.link_breaks |= self.draw.random() < 0.3

    def slows(self) -> None:
        self.session.cut_takes = self.draw.choice((0, 30, 1024))

    def _says(self) -> None:
        self.held = self.session.link_holds
        if not self.held:
            self.linked = not self.session.link_breaks
            self.decided["link broken"] += self.session.link_breaks
            self.breaks += self.session.link_breaks

    def _why(self) -> str:
        if not self.raw:
            return ""
        if self.screen != self.last:
            return "different"
        if self.caps:
            return "equal, for a caps"
        return next((why for rev, why in self.awaited.items() if rev <= self.rev), "")

    def passes(self, ticks: int) -> tuple[int, list[tuple[int, str]]]:
        if self.held and not self.session.link_holds:
            past = self.at > self.next_at
            self.decided[f"link held {'past the wait' if past else 'for less'}"] += 1
            self._says()
        due, why = max(self.at, self.next_at), self._why()
        if not why or not self.linked or self.held or due > self.at + ticks:
            self.at += ticks
            return ticks, []
        if self.draw.random() < 0.5:
            self.decided["one more thing right behind it"] += 1
            comes = self.draw.choice((self.hears, self.replies, self.again))
            self.session.behind = due, comes
            ticks = due - self.at
        self.decided[why] += 1
        self.decided["waited for the one before"] += due > self.at
        self.decided["cut slowly"] += self.session.cut_takes > 0
        sent_at = due + self.session.cut_takes
        self.at, self.next_at = max(sent_at, self.at + ticks), sent_at + APART
        self.cuts += 1
        self.last, self.caps = self.screen, False
        self.awaited = {rev: why for rev, why in self.awaited.items() if rev > self.rev}
        self._says()
        return ticks, [(sent_at, message(self.raw, self.cuts))]


def test_in_any_order_what_goes_out_and_when_is_what_the_rules_say() -> None:
    draw, decided = Random(SEED), Counter[str]()

    async def sessions() -> None:
        real = AssertionError("a wait on the real clock")
        patch.object(asyncio.get_running_loop(), "call_at", side_effect=real).start()
        for n in range(SESSIONS):
            rules = Rules(draw, decided)
            session = rules.session
            for turn in range(TURNS):
                rules.acts()
                ticks, due = rules.passes(draw.choice(TIMES))
                await session.passes(ticks)
                step = f"seed {SEED}, session {n}, turn {turn}"
                assert session.reads <= MOST_READS, step
                got = session.sent, session.cuts, session.saying, session.states.rev()
                expected = due, rules.cuts, rules.held, rules.rev
                assert got == expected, step
                assert rules.broke == rules.breaks, step
                session.sent.clear()
            rules.running.cancel()

    asyncio.run(sessions())
    assert {rule: decided[rule] for rule in RULES if decided[rule] < 50} == {}
