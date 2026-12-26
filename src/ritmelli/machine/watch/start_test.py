import threading
import time
from collections.abc import Sequence
from dataclasses import replace
from types import SimpleNamespace
from typing import Any, override
from unittest.mock import Mock, call

import pytest

from ritmelli.audio import run as audio
from ritmelli.audio.core.meters import Meter
from ritmelli.audio.mock import meter
from ritmelli.diagnostics.box import Job, running
from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.watch import start
from ritmelli.machine.watch.parts import Part, parts
from ritmelli.machine.watch.parts_test import scripted
from ritmelli.reports.allowlist_test import SECRETS

NIGHT = 8 * 3600.0
SILENCE = meter(0, 0.0)
STALL = ("stall.sound", {"seconds": 3.0})


def over(lasted: float, /) -> tuple[str, Any]:
    return "stall.sound", {"over": True, "lasted_seconds": lasted}


def silence(*frames: int | None) -> list[Meter | None]:
    """The meters of a sound with no song on: the frame goes on, and not `aired`."""
    return [None if each is None else replace(SILENCE, frame=each) for each in frames]


class Pc:
    """A PC on for a NIGHT when the watch starts. Its clock goes on by each wait of the
    watch, and then by what holds the whole app in that turn. In the last wait the app
    closes: it stops the watch once each job ended."""

    def __init__(self, recorded: Told, monkeypatch: pytest.MonkeyPatch, /) -> None:
        self.recorded, self.patch = recorded, monkeypatch

    def told(
        self, *held: float, sound: str | Sequence[Meter | None], closed: float = 0.0
    ) -> list[tuple[str, Any]]:
        """The code and the numbers of each line. `sound` is the script of the sound, or
        the meters the one of the app gives: the first as the watch starts, and the last
        from then on. The app closes `closed` seconds after the last turn."""
        now, left, ended = NIGHT, iter(held), threading.Event()

        class Paced(threading.Event):
            @override
            def wait(self, timeout: float | None = None) -> bool:
                nonlocal now
                if (seconds := next(left, None)) is None:
                    running.clear()
                    now += closed
                    ended.set()
                    return True
                now += (timeout or 0.0) + seconds
                return False

        self.patch.setattr(start, "Event", Paced)
        self.patch.setattr(start, "time", SimpleNamespace(monotonic=lambda: now))

        def watched(began: float, /) -> list[Part]:
            return [scripted(sound, began)] if isinstance(sound, str) else parts(began)

        meters = iter(sound)
        self.patch.setattr(start, "parts", watched)
        self.patch.setattr(audio, "meter", lambda: next(meters, sound[-1]))
        self.recorded.clear()
        stop = start.start()
        assert ended.wait(1)
        stop()
        lines = self.recorded
        return [(each.get("code", each["kind"]), each.get("numbers")) for each in lines]


@pytest.fixture
def pc(recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Pc:
    return Pc(recorded, monkeypatch)


def test_a_sound_that_gives_no_new_frame_is_told_once(pc: Pc) -> None:
    frames = [None, *(meter(each, 0.0) for each in (0, 0, 0, 0, 0, 0, 1))]
    assert pc.told(*[0.0] * 7, sound=frames) == [STALL, over(6.0)]
    assert "stuck" not in str(pc.recorded)


def test_only_a_frame_newer_than_the_one_the_wait_began_with_is_a_sound_that_goes_on(
    pc: Pc,
) -> None:
    pc.patch.setattr(threading.current_thread(), "name", "ritmelli-sound")
    late = silence(None, None, 0, 0, 0, 0, 0, 1, 2, 3)
    assert pc.told(*[0.0] * 9, sound=late) == [STALL, over(5.0)]
    played = silence(None, None, 1, 2, 3, 4, 5, 5, 5, 5, 6)
    assert pc.told(*[0.0] * 10, sound=played) == [STALL, over(4.0)]
    first = pc.recorded[0]["threads"][0]
    assert (first["name"], first["stuck"]) == ("ritmelli-sound", True)
    assert pc.told(*[0.0] * 4, sound=silence(7, 7, 7, 7, 8)) == [STALL, over(4.0)]
    assert pc.told(0.0, NIGHT, 0.0, 0.0, 0.0, sound=silence(1, 2, 50)) == [STALL]
    assert pc.told(0.0, 0.0, 0.0, sound=silence(None)) == [STALL]


def test_a_night_asleep_is_no_part_of_a_stall_and_the_wait_starts_over(pc: Pc) -> None:
    assert pc.told(0.0, 0.0, NIGHT, 0.0, 0.0, sound="xxxxx") == []
    assert pc.told(0.0, 0.0, NIGHT, 0.0, 0.0, 0.0, sound="xxxxxxx") == [STALL]
    assert pc.told(2.0, sound="x") == []
    assert pc.told(0.0, 1.5, sound="xxx") == [("stall.sound", {"seconds": 3.5})]
    due = [("stall.sound", {"seconds": pytest.approx(3.99)})]
    assert pc.told(1.99, 0.0, sound=silence(7)) == due
    quiet = [STALL, over(4.0), ("stall.sound", {"seconds": 60.75})]
    script = "xxx." + "x" * 62
    assert pc.told(*[0.0] * 4, NIGHT, 0.75, *[0.0] * 59, sound=script) == quiet


def test_a_stall_already_told_goes_on_without_the_turn_the_app_was_suspended(
    pc: Pc,
) -> None:
    assert pc.told(0.0, 0.0, 0.0, 9.0, 0.0, sound="xxxx") == [STALL, over(4.0)]
    assert pc.told(*[0.0] * 8, 90.0, 0.0, sound="x" * 9) == [STALL, over(9.0)]


def test_as_the_app_closes_a_stall_already_told_may_end_and_no_new_one_is_told(
    pc: Pc,
) -> None:
    assert pc.told(0.0, 0.0, 0.0, sound="xxx.", closed=0.5) == [STALL, over(3.5)]
    assert pc.told(0.0, 0.0, 0.0, sound="xxxx", closed=0.5) == [STALL]
    assert pc.told(0.0, 0.0, sound="xxx", closed=1.0) == []
    assert pc.told(0.0, 0.0, 0.0, sound="xxx.", closed=NIGHT) == [STALL, over(3.0)]
    broken: list[Any] = [*silence(7, 7, 7, 7), "no meter"]
    assert pc.told(0.0, 0.0, 0.0, sound=broken) == [STALL, ("fault", None)]


def test_a_job_that_holds_the_app_open_is_told_twice_and_without_the_night_asleep(
    pc: Pc,
) -> None:
    pc.patch.setitem(running, 0, Job(0, "box", "skip", 0))
    assert pc.told(0.0, 0.0, 0.0, NIGHT, *[0.0] * 6, sound="") == [
        ("stall.box", {"seconds": 5.0}),
        ("stall.box", {"over": True, "lasted_seconds": 6.0}),
    ]


@pytest.mark.timeout(10)
def test_a_turn_that_breaks_leaves_a_fault_and_stop_does_not_wait_out_one_that_hangs(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    hung, freed, broken = threading.Event(), threading.Event(), iter([True])

    class Eager(threading.Event):
        @override
        def wait(self, timeout: float | None = None) -> bool:
            return self.is_set()

    def ask() -> tuple[bool, None]:
        if next(broken, False):
            raise LookupError(*SECRETS)
        hung.set()
        return freed.wait(5), None

    stopping = Mock(wraps=Eager(), join=Mock())
    monkeypatch.setattr(start, "Event", lambda: stopping)
    only = Mock(return_value=[Part("stall.sound", 3.0, ask, 0.0)])
    monkeypatch.setattr(start, "parts", only)
    stop = start.start()
    assert hung.wait(5)
    [thread] = [each for each in threading.enumerate() if each.name == start.NAME]
    stopping.join.side_effect = thread.join
    monkeypatch.setattr(thread, "join", stopping.join)
    began = time.monotonic()
    stop()
    took = time.monotonic() - began
    assert stopping.mock_calls[-2:] == [call.set(), call.join(1.0)]
    freed.set()
    thread.join(5)
    assert (0.9 < took < 2, thread.daemon, thread.is_alive()) == (True, True, False)
    [fault] = recorded
    assert fault["opens"]
    assert (fault["where"], fault["fault"]["type"]) == ("stall-watch", "LookupError")
    assert not [each for each in SECRETS if each in str(recorded)]
