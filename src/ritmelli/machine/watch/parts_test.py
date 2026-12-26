import asyncio
import threading
import time
from typing import override

import pytest

from ritmelli.audio.device import Nothing
from ritmelli.audio.quick_sound_cache_test import idle
from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.watch import parts
from ritmelli.machine.watch.parts import Part
from ritmelli.reports.allowlist_test import SECRETS


def scripted(seconds: str, began: float = 0.0, /) -> Part:
    """At a dot it went on, at an x it stands still, and after the last it goes on."""
    asked = iter(seconds)
    return Part("stall.sound", 3.0, lambda: (next(asked, ".") == ".", None), began)


def told_at(recorded: Told, seconds: str, /) -> list[int]:
    """Asks a part once a second. Gives the second of each line told."""
    part, at = scripted(seconds), list[int]()
    for second in range(1, len(seconds) + 1):
        part.see(float(second))
        at += [second] * (len(recorded) - len(at))
    return at


def test_a_stall_is_told_when_it_is_due_and_when_it_is_over(recorded: Told) -> None:
    assert told_at(recorded, "..xxxxxxx..xx.") == [5, 10]
    said = [(each["kind"], each["code"], each["opens"]) for each in recorded]
    assert said == [("stall", "stall.sound", True), ("health", "stall.sound", False)]
    numbers = [each["numbers"] for each in recorded]
    assert numbers == [{"seconds": 3.0}, {"over": True, "lasted_seconds": 8.0}]
    for third_look, seconds in ((256.001, 3.0), (256.0006, 3.0), (256.0, 3.999)):
        recorded.clear()
        part = scripted("xxxx", 253.001)
        for now in (254.001, 255.001, third_look, third_look + 1.0):
            part.see(now)
        assert [each["numbers"] for each in recorded] == [{"seconds": seconds}]


def test_a_part_that_comes_and_goes_for_5_min_leaves_two_lines_a_minute_at_most(
    recorded: Told,
) -> None:
    at = told_at(recorded, "xxxxxxxxxx..." * 23)
    assert at == [3, 11, 71, 76, 136, 141, 201, 206, 266, 271]


def test_a_sound_stuck_in_a_driver_is_told_from_its_first_block_with_its_line(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered, left = threading.Event(), threading.Event()

    def held(*_names: str) -> None:
        entered.set()
        left.wait()

    class Driver(Nothing):
        @override
        def voice(self) -> None:
            held(*SECRETS)

    sound = idle()
    monkeypatch.setattr(parts.audio, "meter", sound.meter)
    sound.use(Driver(), 0)
    sound.start()
    assert entered.wait(1)
    part = Part("stall.sound", 0.0, parts.sound(), 0.0)
    part.see(0.0)
    left.set()
    while sound.meter() is None:
        time.sleep(0.01)
    part.see(1.0)
    sound.stop()
    [stall, over] = recorded
    stuck = stall["threads"][0]
    assert (stuck["stuck"], over["numbers"]["over"]) == (True, True)
    lines = [each["function"] for each in stuck["frames"]]
    assert lines[lines.index("voice") :][:2] == ["voice", "held"]
    assert not [each for each in SECRETS if each in str(recorded)]


def test_a_connection_held_by_a_request_is_told_and_one_that_ended_or_closed_is_not(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    loop, entered, left = asyncio.new_event_loop(), threading.Event(), threading.Event()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    part = Part("stall.connection", 1.0, parts.connection(loop), 0.0)

    async def request(*_names: str) -> None:
        entered.set()
        left.wait()

    def see_once_it_answered(now: float) -> None:
        asyncio.run_coroutine_threadsafe(asyncio.sleep(0), loop).result(1)
        part.see(now)

    thread.start()
    see_once_it_answered(1.0)
    asyncio.run_coroutine_threadsafe(request(*SECRETS), loop)
    assert entered.wait(1)
    for now in (3.0, 4.0):
        part.see(now)
    left.set()
    see_once_it_answered(6.0)
    loop.call_soon_threadsafe(loop.stop)
    thread.join(1)
    for now in (71.0, 72.0, 73.0):
        part.see(now)
    loop.close()
    for now in (81.0, 82.0):
        part.see(now)
    monkeypatch.setattr(loop, "is_running", lambda: True)
    part.see(83.0)
    [stall, over] = recorded
    assert stall["numbers"] == {"seconds": 1.0}
    assert over["numbers"] == {"over": True, "lasted_seconds": 3.0}
    stuck = stall["threads"][0]
    assert (stuck["stuck"], stuck["name"]) == (True, thread.name)
    assert not [each for each in SECRETS if each in str(recorded)]


def test_a_connection_that_ends_before_it_ever_answered_is_not_told(
    recorded: Told,
) -> None:
    loop, entered, left = asyncio.new_event_loop(), threading.Event(), threading.Event()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    part = Part("stall.connection", 1.0, parts.connection(loop), 0.0)

    def held() -> None:
        entered.set()
        left.wait()
        loop.stop()

    loop.call_soon(held)
    thread.start()
    assert entered.wait(1)
    part.see(0.5)
    left.set()
    thread.join(1)
    for now in (9.0, 10.0):
        part.see(now)
    loop.close()
    for now in (19.0, 20.0):
        part.see(now)
    assert recorded == []
