import asyncio
from collections import Counter
from random import Random
from typing import get_args

from ritmelli.audio.raw_voice.gate import Blocked
from ritmelli.ports.session.relay_test import LIMITS
from ritmelli.ports.session.voice import After
from ritmelli.ports.session.voice_test import PART, PCM, TIME, Link, Session, lived

LOOK_S = 0.02


def wait_after(links: list[Link]) -> float:
    """What the contract waits before the next try, with the draw at its highest."""
    nth, waits = -1, LIMITS["retry_waits_s"]
    for link in links:
        steady = link.up and link.out - link.up >= LIMITS["retry_reset_s"]
        nth = 0 if steady else nth + 1
    return 1.5 * waits[min(nth, len(waits) - 1)]


class Drawn:
    """Acts at random on one session, next to a model of what has to come of it."""

    def __init__(self, session: Session, draw: Random, seen: Counter[str]) -> None:
        self.session, self.voice = session, session.voice
        self.draw, self.seen = draw, seen
        self.call: bool | None = None
        self.link: Link | None = None
        self.text = self.asked = self.reads = False
        self.again = self.refused = self.over = False
        self.texts = self.known = self.owed = self.told = 0
        self.why = self.before = ""
        self.start = self.acted = self.since = session.now()

    def turn_text(self) -> None:
        self.text = not self.text
        if self.text:
            self.texts, self.refused = self.texts + 1, False
            self.voice.linked(str(self.texts))
        else:
            self.call = self.link = None
            self.again = False
            self.voice.dropped()

    def turn_mic(self) -> None:
        if self.text:
            self.call = self.draw.random() < 0.7
            self.owed += not self.call
            self.voice.mic(self.call)

    def turn_on(self) -> None:
        self.session.has_mic = self.draw.random() < 0.9
        self.asked = True
        self.reads = self.reads or (self.session.has_mic and not self.over)
        self.voice.turn(True)

    def turn_off(self) -> None:
        self.reads = self.again = False
        self.link = None
        self.voice.turn(False)

    def come_up(self) -> None:
        if self.link and self.link.up is None:
            self.link.opened()

    def block(self) -> None:
        if self.reads:
            reasons = [None, *get_args(Blocked)]
            [self.session.rings[-1].shut] = self.draw.choices(reasons, [7] + [1] * 7)

    def hold(self) -> None:
        for link in self.session.links[-1:]:
            link.held.set() if self.draw.random() < 0.8 else link.held.clear()

    def turn_busy(self) -> None:
        self.session.busy = self.draw.random() < 0.4

    def end(self) -> None:
        if self.link:
            [after] = self.draw.choices(get_args(After), (20, 1, 1))
            self.link.ends.set_result(after)
            self.link, self.again = None, after == "again"
            self.refused, self.over = after == "next_link", after == "never"
            self.reads = not self.over

    def reason(self) -> str:
        if self.link is None or self.link.up is None:
            return "closed" if self.asked else ""
        muted = "open" if self.call else "call_mute"
        return self.session.rings[-1].shut or muted

    async def step(self) -> None:
        acts = {
            self.turn_on: 9,
            self.turn_mic: 9,
            self.come_up: 9,
            self.block: 6,
            self.turn_text: 1 if self.text else 9,
            self.turn_off: 1,
            self.turn_busy: 1,
            self.hold: 1,
        }
        self.acted, lines = self.session.now(), self.session.lines
        many = self.draw.randint(1, 4)
        for act in self.draw.choices([*acts], [*acts.values()], k=many):
            act()
        self.check_gate()
        if self.draw.random() < 0.1:
            self.end()
        if (why := self.reason()) != self.why:
            unsaid = self.told == len(lines) and self.why not in ("", self.before)
            self.seen["a reason too short to say"] += unsaid and self.why != "open"
            self.before = lines[-1][1].removeprefix("voice ") if lines else ""
            self.why, self.since, self.told = why, self.acted, len(lines)
        steady = self.session.busy or (self.link and self.link.up)
        gap = self.draw.choice((0.05, 0.05, 0.4, 0.8, 1.2, 1.2, 34 if steady else 2))
        await asyncio.sleep(gap * self.draw.uniform(0.9, 1.1))
        self.check_links()
        self.check_lines()
        self.check_gate()

    def check_links(self) -> None:
        links, wait, due = self.session.links, 0.0, self.acted
        if self.again:
            wait = wait_after(links[: self.known])
            due = links[self.known - 1].out + wait
        told = self.text and self.call is not None and not self.refused
        may = told and self.reads and not any(link.live for link in links[: self.known])
        for link in links[self.known :]:
            assert (may, link.resume) == (True, str(self.texts))
            assert 0 <= round(link.at - due, 6) <= LOOK_S
            self.seen[f"a try after {wait} s"] += 1
            self.seen["a wait back to the first"] += self.known > 1 and wait == 1.5
            self.known, self.owed = self.known + 1, 0
            self.link, self.again = link if link.live else None, not link.live
            wait = wait_after(links[: self.known])
            may, due = self.again, link.out + wait
        now = self.session.now()
        assert not may or now - due < LOOK_S
        assert len(links) + self.texts <= 30 + (now - self.start) / 2
        self.seen["no try after a 4400"] += self.over
        self.seen["no try with a refused resume"] += told < self.text and self.reads

    def check_lines(self) -> None:
        said = self.session.lines[self.told :]
        soonest, latest = (0, LOOK_S) if self.why == "open" else (1, 1 + 2 * LOOK_S)
        for at, line in said:
            assert (line, self.why != self.before) == (f"voice {self.why}", True)
            assert soonest <= round(at - self.since, 6) <= latest
        assert len(said) <= 1
        lasted = self.session.now() - self.since
        assert said or self.why == self.before or lasted < latest

    def check_gate(self) -> None:
        rings = self.session.rings
        assert sum(not ring.closed for ring in rings) == self.reads
        assert not self.reads or rings[-1].allowed == (self.call is True)
        if self.link and self.link.up:
            sound = PCM if self.reason() == "open" else TIME
            assert self.link.frames.due() == PART * self.owed + sound
            self.owed = 0


def test_any_order_of_steps_keeps_the_waits_the_lines_and_the_gate() -> None:
    seen, draw = Counter[str](), Random(119)

    @lived
    async def one(session: Session) -> None:
        drawn = Drawn(session, draw, seen)
        for _ in range(50):
            await drawn.step()
        seen.update(line for _, line in session.lines)

    for _ in range(40):
        one()
    assert (len(seen), min(seen.values()) >= 5) == (18, True), seen
