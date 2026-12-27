"""Never merged. Why three scenarios of the link fall on Windows."""

import asyncio
import inspect
import json
import traceback
from collections.abc import Awaitable, Callable
from operator import methodcaller
from socket import SHUT_RDWR
from typing import Any

import pytest

from ritmelli.ports.session import link, link_refused_test, link_test
from ritmelli.ports.session.link_test import LATER, PING, WELCOME, Scripted, use

CUTS = """        wire.write(last)
        wire.get_extra_info("socket").shutdown(SHUT_RDWR)
"""
SOURCE = inspect.getsource(link_test.told)
EXPIRED = b"\x88\x02" + (4401).to_bytes(2)


def waiting(wire: Any) -> str:
    fut = getattr(wire, "_write_fut", None)
    return f"{wire.get_write_buffer_size()} bytes not sent yet, the send before: {fut}"


def cut(wire: Any) -> None:
    print("at the cut:", waiting(wire))
    wire.get_extra_info("socket").shutdown(SHUT_RDWR)


def cut_once_sent(wire: Any) -> None:
    if wire.get_write_buffer_size():
        asyncio.get_running_loop().call_soon(cut_once_sent, wire)
    else:
        cut(wire)


def told_with(cuts: Callable[[Any], None]) -> Any:
    assert CUTS in SOURCE
    changed = SOURCE.replace(CUTS, "        wire.write(last)\n        cuts(wire)\n")
    names = {**vars(link_test), "cuts": cuts}
    exec(changed, names)
    return names["told"]


@pytest.mark.parametrize("cuts", [cut, cut_once_sent])
def test_the_last_frame_of_a_relay_that_leaves(cuts: Callable[[Any], None]) -> None:
    heard = told_with(cuts)(last=EXPIRED)
    print("the link heard", heard)
    assert heard[0] == "expired"


@pytest.mark.parametrize(
    "name",
    [
        "test_a_close_of_the_relay_ends_the_session_or_only_drops_the_link",
        "test_an_end_of_the_relay_is_final_before_and_after_its_welcome",
    ],
)
def test_the_scenario_that_fell_with_a_cut_that_waits(
    name: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(link_refused_test, "told", told_with(cut_once_sent))
    getattr(link_refused_test, name)()
    capsys.readouterr()


class Silent:
    def __init__(self, new: Callable[[str], link.Link], relay: Scripted) -> None:
        self.at, self.new, self.relay = 0.0, new, relay

    async def after(self, due: float, waits: Any, drops: bool = True) -> None:
        start, task = self.at, asyncio.ensure_future(waits)
        for step in (*(n / 4 for n in range(int(4 * due))), due - 0.05, due):
            assert not task.done(), f"over before {step} s, of {due} s: {task!r}"
            self.at = start + step
            for _ in range(100):
                await asyncio.sleep(0)
        assert task.done(), f"not over after {due} s: {task!r}"
        assert isinstance(task.exception(), OSError) == drops, repr(task.exception())

    async def opened(self, late: float, *frames: Any) -> link.Link:
        self.relay.late, self.relay.frames = late, frames
        await (one := self.new("1.2.0")).open(invite="A", resume=None)
        return one


PAUSE, RESUME = methodcaller("pause_reading"), methodcaller("resume_reading")
BIG, NEAR = "x" * 2**24, 9.5


async def filled(one: link.Link, full: bool) -> None:
    """With full, a first message takes all that the network takes unread."""
    if full:
        one.first = asyncio.ensure_future(one.say(BIG))  # type: ignore[attr-defined]
        for _ in range(10):
            await asyncio.sleep(0)
        print("the first message of 16 MiB went:", one.first.done())  # type: ignore[attr-defined]


async def no_answer(my: Silent, _: bool) -> None:
    await my.after(link.OPEN_S, my.opened(10.5))


async def late_welcome(my: Silent, _: bool) -> None:
    await my.after(2 * link.OPEN_S - 1, my.opened(NEAR, NEAR, WELCOME), drops=False)


async def only_later(my: Silent, _: bool) -> None:
    opens = my.opened(NEAR - 0.5, 5.0, LATER, 4.0, LATER)
    await my.after(2 * link.OPEN_S - 1, opens)


async def quiet(my: Silent, _: bool) -> None:
    one = await my.opened(0.0, WELCOME, methodcaller("write", PING))
    await my.after(65, asyncio.wait_for(anext(one.messages()), 65))


async def two_says(my: Silent, full: bool) -> None:
    one = await my.opened(0.0, WELCOME, PAUSE)
    await filled(one, full)
    says, other = (asyncio.ensure_future(one.say(BIG)) for _ in range(2))
    await my.after(link.HEARTBEAT_S * 1.5, anext(one.messages()))
    print("the says are over:", says.done(), other.done())
    assert says.cancel(), f"the first say is over: {says!r}"
    with pytest.raises(asyncio.CancelledError):
        await other


async def long_end(my: Silent, full: bool) -> None:
    one = await my.opened(0.0, WELCOME, PAUSE)
    await filled(one, full)
    late = asyncio.ensure_future(one.say(LATER))
    ends = asyncio.wait_for(one.end(BIG), 2.5)
    await my.after(link.CLOSE_S * 2, ends, drops=False)
    assert isinstance(late.exception(), OSError)


async def slow_end(my: Silent, _: bool) -> None:
    slow = await my.opened(0.0, WELCOME, PAUSE, 0.75, RESUME)
    await my.after(0.75, slow.end("idle"), drops=False)


async def slow_end_while_read(my: Silent, _: bool) -> None:
    slow = await my.opened(0.0, WELCOME, PAUSE, 0.75, RESUME)
    both = anext(slow.messages()), slow.end("idle")
    await my.after(0.75, asyncio.gather(*both, return_exceptions=True), drops=False)


async def broken_late(my: Silent, _: bool) -> None:
    await my.after(link.OPEN_S + 0.25, my.opened(0.0, NEAR, "{", 0.75), drops=False)


SECTIONS: list[tuple[Callable[[Silent, bool], Awaitable[None]], bool]] = [
    (no_answer, False),
    (late_welcome, False),
    (only_later, False),
    (quiet, False),
    (two_says, False),
    (two_says, True),
    (long_end, False),
    (long_end, True),
    (slow_end, False),
    (slow_end_while_read, False),
    (broken_late, False),
]


@pytest.mark.parametrize(("section", "full"), SECTIONS)
def test_a_wait_for_a_silent_relay(
    section: Any, full: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def used(new: Any) -> None:
        my = Silent(new, relay)
        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: my.at)
        try:
            await section(my, full)
        except BaseException:
            print(f"at {my.at}\n{traceback.format_exc()}")
            raise
        finally:
            for wire in relay.wires:
                wire.abort()

    use(relay := Scripted(packs=False), used)


def test_a_failure_with_the_wires_left_open(monkeypatch: pytest.MonkeyPatch) -> None:
    """The shape of the hang: a failure before the wires are cut, on a frozen clock."""

    async def used(new: Any) -> None:
        my = Silent(new, relay)
        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: my.at)
        await my.opened(0.0, WELCOME, PAUSE)
        raise ValueError(json.dumps("a failure that nobody will see"))

    use(relay := Scripted(packs=False), used)
