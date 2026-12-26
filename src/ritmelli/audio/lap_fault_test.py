import re
import threading
from collections.abc import Callable
from itertools import cycle
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from ritmelli.audio.feeder_test import opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.messages import RingFailed
from ritmelli.audio.ring import Lap
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer
from ritmelli.audio.sound_tuning_test import broken
from ritmelli.diagnostics import calls


def failing(heard: Heard, log: Path | None) -> Sound:
    return Sound(
        broken, no_dll, opener(), drawer(), 12000, Realtime(), heard, log, None
    )


def test_the_pump_tells_the_lines_of_a_lap_that_failed_and_the_m1_line_has_none(
    recorded: list[calls.Record], tmp_path: Path
) -> None:
    threads: list[str] = []

    def put(record: calls.Record) -> None:
        threads.append(threading.current_thread().name)
        recorded.append(record)

    calls.record_with(put)
    heard, log = Heard(), tmp_path / "m1.jsonl"
    sound = failing(heard, log)
    sound.start()
    assert heard.wait(RingFailed, 1)
    sound.stop()
    [told] = recorded
    frames = told["fault"]["frames"]
    assert [(each["file"], each["function"]) for each in frames] == [
        ("audio/ring.py", "run"),
        ("audio/ring.py", "_ring"),
        ("audio/sound_tuning_test.py", "broken"),
    ]
    assert frames[-1]["line"] == broken.__code__.co_firstlineno + 1
    assert (threads, told["where"], told["opens"]) == (["ritmelli-pump"], "lap", False)
    assert "magic" not in str(told)
    line = log.read_text("utf-8").splitlines()[0]
    said = '"event": "RingFailed", "reason": "the ring has magic 0x0"'
    assert re.fullmatch(rf'{{"time": [\d.]+, {said}}}', line)


def test_a_ring_that_fails_at_each_retry_is_told_once_in_a_while_with_the_count(
    recorded: list[calls.Record], monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [0.0]
    bodies: dict[str, Callable[[], None]] = {}

    def held(target: Callable[[], None], name: str, daemon: bool) -> None:
        bodies[name] = target

    def one_lap(lap: Lap, _running: Callable[[], bool]) -> None:
        lap.run(clock[0])

    stopped = SimpleNamespace(wait=Mock(side_effect=cycle([False, True])))
    monkeypatch.setattr("ritmelli.audio.sound.Thread", held)
    monkeypatch.setattr("ritmelli.audio.sound.Event", lambda: stopped)
    monkeypatch.setattr("ritmelli.audio.sound.loop", one_lap)
    monkeypatch.setattr(calls.time, "monotonic", lambda: clock[0])
    failing(Heard(), None)
    for second in range(180):
        clock[0] = float(second)
        bodies["ritmelli-sound"]()
        bodies["ritmelli-pump"]()
    assert [told.get("more") for told in recorded] == [None, 59, 59]
