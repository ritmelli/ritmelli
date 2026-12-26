import _thread
import gc
import threading
import weakref
from collections.abc import Generator
from contextlib import contextmanager
from queue import SimpleQueue

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics.calls_test import Told
from ritmelli.diagnostics.trace_test import here


def waits(deep: int, came: SimpleQueue[int], leave: SimpleQueue[None]) -> object:
    if deep:
        return waits(deep - 1, came, leave)
    return came.put(threading.get_ident()), leave.get()


@contextmanager
def waiting(count: int) -> Generator[list[int]]:
    came, leave = SimpleQueue[int](), SimpleQueue[None]()
    threads = [
        threading.Thread(target=waits, args=(20, came, leave), name="sound")
        for _ in range(count)
    ]
    for each in threads:
        each.start()
    try:
        yield [came.get() for _ in threads]
    finally:
        for _ in threads:
            leave.put(None)
        for each in threads:
            each.join()


def test_a_stall_has_the_last_lines_of_each_thread_and_marks_the_stuck_one(
    recorded: Told,
) -> None:
    with waiting(1) as [stuck]:
        assert diagnostics.stall("stall.sound", opens=True, thread=stuck, seconds=30.0)
        assert diagnostics.stall(
            "stall.devices", opens=True, thread=stuck, job="OpenDevices", seconds=30.0
        )
        assert not diagnostics.stall(
            "stall.devices", opens=True, thread=stuck, still=lambda: False
        )
        diagnostics.stall("stall.interpreter", opens=False, thread=None)
    [known, with_job, unknown] = [told.pop("threads") for told in recorded]
    for told in recorded:
        del told["at"], told["up"]
    assert recorded == [
        {
            "kind": "stall",
            "opens": opens,
            "process": "app",
            "code": code,
            "numbers": numbers,
            **job,
        }
        for opens, code, numbers, job in (
            (True, "stall.sound", {"seconds": 30.0}, {}),
            (True, "stall.devices", {"seconds": 30.0}, {"job": "OpenDevices"}),
            (False, "stall.interpreter", {}, {}),
        )
    ]
    file = {"file": "diagnostics/stall_test.py"}
    calling, last = here(waits.__code__, 2) | file, here(waits.__code__, 3) | file
    sound = {"name": "sound", "frames": [*[calling] * 11, last]}
    assert known[0] == with_job[0] == sound | {"stuck": True}
    assert sound in unknown
    [asks] = [each for each in known if each.get("name") == "MainThread"]
    assert [each["function"] for each in asks["frames"][-2:]] == ["stall", "_threads"]
    assert not [each for each in [*known[1:], *unknown] if "stuck" in each]


def test_a_stall_among_many_threads_never_leaves_out_the_stuck_one(
    recorded: Told,
) -> None:
    with waiting(30) as threads:
        for stuck in threads:
            diagnostics.stall("stall.sound", opens=True, thread=stuck)
        diagnostics.stall("stall.interpreter", opens=True, thread=None)
    [*known, unknown] = [told["threads"] for told in recorded]
    for told in known:
        assert [each.get("stuck") for each in told] == [True, *[None] * 23]
    names = [each.get("name") for each in unknown]
    assert (names.count("sound"), names.count("MainThread")) == (30, 1)


def test_a_thread_that_threading_does_not_know_has_its_lines_and_no_name(
    recorded: Told,
) -> None:
    came, leave = SimpleQueue[int](), SimpleQueue[None]()
    _thread.start_new_thread(waits, (0, came, leave))
    diagnostics.stall("stall.window", opens=True, thread=came.get())
    leave.put(None)
    assert [*recorded[0]["threads"][0]] == ["stuck", "frames"]


def test_a_stall_holds_nothing_of_a_thread_that_ended_since(
    recorded: Told, request: pytest.FixtureRequest
) -> None:
    request.addfinalizer(gc.enable)
    gc.disable()
    with waiting(1) as [stuck]:
        diagnostics.stall("stall.sound", opens=True, thread=stuck)
        [ended] = [
            weakref.ref(each) for each in threading.enumerate() if each.ident == stuck
        ]
    assert ended() is None
