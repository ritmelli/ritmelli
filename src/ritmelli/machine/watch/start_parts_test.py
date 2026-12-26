import sys
import threading
from collections.abc import Callable, Container, Iterable
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.audio.mock import meter
from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.watch.parts import WINDOW_S, Part, responds
from ritmelli.machine.watch.start import Clocks, StallWatch
from ritmelli.machine.watch.start_test import Pc, silence
from ritmelli.machine.watch.start_test import pc as pc
from ritmelli.ports.window import run as window


def test_each_part_is_told_in_its_own_time_and_off_windows_there_is_no_window(
    pc: Pc,
) -> None:
    def told_on(platform: str) -> list[tuple[str, Any]]:
        frames = (meter(each, 0.0) for each in (0, 0, 0, 0, 0, 1, 2, 3))
        hung = iter([None, None, *[threading.get_ident()] * 6, None])
        pc.patch.setattr(window, "hung", lambda: next(hung))
        pc.patch.setattr(sys, "platform", platform)
        told = pc.told(*[0.0] * 9, sound=[None, None, *frames])
        pc.loop.call_soon_threadsafe.assert_called_once()
        return told

    anywhere = [
        ("stall.sound", {"seconds": 3.0}),
        ("stall.connection", {"seconds": 5.0}),
        ("stall.sound", {"over": True, "lasted_seconds": 5.0}),
    ]
    pc.loop = Mock(is_running=lambda: True)
    assert told_on("linux") == anywhere
    assert told_on("win32") == [
        *anywhere,
        ("stall.window", {"seconds": 5.0}),
        ("stall.window", {"over": True, "lasted_seconds": 6.0}),
    ]
    assert "stuck" not in str(pc.recorded[1])
    stuck = pc.recorded[3]["threads"][0]
    assert (stuck["stuck"], stuck["name"]) == (True, "MainThread")


def test_a_window_counts_from_the_look_that_first_hears_that_it_does_not_respond(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    def told(looks: Iterable[int], hung: Container[int]) -> list[tuple[int, Any]]:
        now, lines = 0, list[tuple[int, Any]]()
        monkeypatch.setattr(window, "hung", lambda: 7 if now in hung else None)
        part = Part("stall.window", WINDOW_S, responds(), 0)
        watch = StallWatch([part], Clocks(0, 0, 0))
        for now in looks:
            recorded.clear()
            watch.turn(Clocks(now, now, 0), last=False)
            lines += [(now, *each["numbers"].values()) for each in recorded]
        return lines

    assert told(range(1, 10), range(3, 9)) == [(8, 5), (9, True, 6)]
    slept = [1, 2, *range(12, 21)]
    assert told(slept, range(13, 20)) == [(12, 10), (18, 5), (20, True, 7)]
    assert told(slept, range(12, 20)) == [(12, 10), (17, 5), (20, True, 8)]
    long_after = [(6, 5), (18, 10), (19, True, 8)]
    assert told([*range(1, 9), 18, 19], range(1, 19)) == long_after
    assert told(range(1, 14), [3, 4, 5, 6, *range(8, 14)]) == [(13, 5)]


def test_a_connection_and_a_window_are_told_when_due_and_no_sooner(pc: Pc) -> None:
    def told(*held: float) -> list[tuple[str, Any]]:
        return pc.told(*held, sound=silence(*range(9)))

    def both(seconds: float) -> list[tuple[str, Any]]:
        numbers = {"seconds": seconds}
        return [("stall.connection", numbers), ("stall.window", numbers)]

    def answered_at_once(answer: Callable[[], None], /) -> None:
        answer()

    pc.loop = Mock(is_running=lambda: True)
    pc.patch.setattr(window, "hung", threading.get_ident)
    pc.patch.setattr(sys, "platform", "win32")
    assert told(0.0, 0.25, 0.25, 0.25, 0.25) == both(5.0)
    assert told(0.0, 0.99, 0.0, 0.0, 0.0) == []
    assert told(0.0, 0.99, 0.0, 0.0, 0.0, 0.0) == both(5.99)
    pc.loop.call_soon_threadsafe = answered_at_once
    assert told(*[0.0] * 6) == both(5.0)[1:]


def test_as_the_app_opens_and_closes_a_connection_and_a_window_that_stop_are_not_told(
    pc: Pc,
) -> None:
    thread, moving = threading.get_ident(), silence(*range(12))
    pc.patch.setattr(sys, "platform", "win32")
    assert pc.told(*[0.0] * 9, sound=moving) == []
    pc.loop.call_soon_threadsafe.assert_not_called()
    pc.loop = Mock(is_running=lambda: True)
    pc.patch.setattr(window, "hung", lambda: thread)
    assert pc.told(*[0.0] * 5, sound=moving, closed=1.0) == []
    hung = iter([*[thread] * 7, None])
    pc.patch.setattr(window, "hung", lambda: next(hung))
    pc.loop = Mock(is_running=Mock(side_effect=[*[True] * 7, False]))
    assert pc.told(*[0.0] * 7, sound=moving, closed=0.49) == [
        ("stall.connection", {"seconds": 5.0}),
        ("stall.window", {"seconds": 5.0}),
        ("stall.connection", {"over": True, "lasted_seconds": 6.49}),
        ("stall.window", {"over": True, "lasted_seconds": 6.49}),
    ]
