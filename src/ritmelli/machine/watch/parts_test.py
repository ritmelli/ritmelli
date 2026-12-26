import threading
import time
from typing import override

import pytest

from ritmelli.audio.device import Nothing
from ritmelli.audio.feeder_test import opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer
from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.watch import parts
from ritmelli.machine.watch.parts import Part
from ritmelli.reports.allowlist_test import SECRETS


def scripted(seconds: str, /) -> Part:
    """At a dot it went on, at an x it stands still, and after the last it goes on."""
    asked = iter(seconds)
    return Part("stall.sound", 3.0, lambda: (next(asked, ".") == ".", None), 0.0)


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


def test_a_part_that_comes_and_goes_for_5_min_leaves_two_lines_a_minute_at_most(
    recorded: Told,
) -> None:
    at = told_at(recorded, "xxxxxxxxxx..." * 23)
    assert at == [3, 11, 71, 76, 136, 141, 201, 206, 266, 271]
    assert all(third - first >= 60 for first, third in zip(at, at[2:], strict=False))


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

    sound = Sound(
        lambda: None, no_dll, opener(), drawer(), 1, Realtime(), Heard(), None, None
    )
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
