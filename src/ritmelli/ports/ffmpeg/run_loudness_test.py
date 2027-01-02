import queue
import sys
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from unittest.mock import Mock, call

import pytest

from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.calls_test import Told
from ritmelli.ports.ffmpeg import run
from ritmelli.ports.ffmpeg.run_test import FFMPEG, exited, of_ffmpeg, told
from ritmelli.ports.ffmpeg.tuning import EXIT_S
from ritmelli.ports.process import child as process
from ritmelli.reports.allowlist_test import SECRETS

SUMMARY = "Summary:\n  Integrated loudness:\n    I:         {} LUFS\n    Threshold: -24.2 LUFS"


def fake_ffmpeg(
    monkeypatch: pytest.MonkeyPatch, script: str
) -> list[tuple[list[str], float]]:
    opened: list[tuple[list[str], float]] = []

    def spawn(argv: Sequence[str], timeout: float) -> process.Child:
        opened.append((list(argv), timeout))
        return process.spawn_below_normal_with_stderr([sys.executable, "-c", script], 9)

    monkeypatch.setattr(run, "spawn_below_normal_with_stderr", spawn)
    return opened


def measured(ffmpeg: Path, stream: str) -> float | None:
    done = queue.SimpleQueue[float | None]()
    run.FileLoudness(ffmpeg).measure(stream, done.put)
    return done.get(timeout=4)


@pytest.mark.timeout(5)
def test_the_loudness_is_the_integrated_one_that_ebur128_says_at_the_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    said = SUMMARY.format("-70.0") + SUMMARY.format("-14.2")
    opened = fake_ffmpeg(monkeypatch, f"import sys; sys.stderr.write({said!r})")
    head = [str(FFMPEG), "-nostdin", "-nostats", "-hide_banner", "-i", "a.wav", "-vn"]
    tail = ["-ac", "2", "-ar", "48000", "-af", "ebur128=framelog=quiet"]
    assert measured(FFMPEG, "a.wav") == -14.2
    assert opened == [([*head, *tail, "-f", "null", "-"], 600.0)]


@pytest.mark.timeout(5)
def test_only_silence_has_no_loudness(monkeypatch: pytest.MonkeyPatch) -> None:
    said = SUMMARY.format("-70.0")
    fake_ffmpeg(monkeypatch, f"import sys; sys.stderr.write({said!r})")
    assert measured(FFMPEG, "a.wav") is None


@pytest.mark.timeout(5)
def test_a_killed_measure_has_no_loudness_and_is_not_told(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = fake_ffmpeg(monkeypatch, "input()")
    done = queue.SimpleQueue[float | None]()
    kill = run.FileLoudness(FFMPEG).measure("a.wav", done.put)
    while not opened:
        time.sleep(0.01)
    kill()
    assert (done.get(timeout=2), recorded) == (None, [])


@pytest.mark.timeout(5)
def test_with_no_ffmpeg_there_is_no_loudness(tmp_path: Path) -> None:
    done = queue.SimpleQueue[float | None]()
    run.FileLoudness(tmp_path / "ffmpeg.exe").measure("a.wav", done.put)()
    assert done.get(timeout=4) is None
    assert measured(tmp_path / "ffmpeg.exe", "a.wav") is None


@pytest.mark.timeout(5)
def test_stop_waits_for_a_measure_that_opens_kills_it_until_it_ends_and_opens_no_other(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = fake_ffmpeg(monkeypatch, "input()")
    spawn = run.spawn_below_normal_with_stderr
    opening, go, waits = threading.Event(), threading.Event(), Mock()

    def held(argv: Sequence[str], timeout: float) -> process.Child:
        opening.set()
        go.wait(2)
        child = spawn(argv, timeout)
        waits.side_effect = child.wait
        monkeypatch.setattr(child, "wait", waits)
        return child

    monkeypatch.setattr(run, "spawn_below_normal_with_stderr", held)
    loudness, done = run.FileLoudness(FFMPEG), queue.SimpleQueue[float | None]()
    before = set(threading.enumerate())
    loudness.measure("a.wav", done.put)
    assert opening.wait(2)
    daemons = [thread.daemon for thread in set(threading.enumerate()) - before]
    stopping = threading.Thread(target=loudness.stop, daemon=True)
    stopping.start()
    stopping.join(0.2)
    waited = stopping.is_alive()
    go.set()
    assert (daemons, waited, done.get(timeout=2)) == ([True], True, None)
    stopping.join()
    assert waits.mock_calls.count(call(EXIT_S)) == 2
    loudness.measure("b.wav", done.put)
    assert (done.get(timeout=2), len(opened), recorded) == (None, 1, [])


def test_a_measure_that_failed_is_told_and_one_of_a_quiet_file_is_not(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ended(
        said: str, code: int, cause: process.Cause | None = None
    ) -> tuple[float | None, list[Record]]:
        spawn = Mock(return_value=exited(said.encode(), code, cause))
        monkeypatch.setattr(run, "spawn_below_normal_with_stderr", spawn)
        return measured(FFMPEG, "a.wav"), told(recorded)

    measure = {"streaming": False, "measures_loudness": 1}
    unknown = f"No such filter: 'ebur218' {SECRETS}"
    assert ended(unknown, 8) == (None, [of_ffmpeg(exit=8, **measure)])
    assert ended(unknown, 0) == (None, [of_ffmpeg(exit=0, **measure)])
    assert ended("", 1, "late") == (None, [of_ffmpeg(exit=1, late=1, **measure)])
    broken = SUMMARY.format("-14.2")
    assert ended(broken, 69) == (-14.2, [of_ffmpeg(exit=69, **measure)])
    assert ended(broken, 0) == (-14.2, [])
    assert ended(SUMMARY.format("-70.0"), 0) == (None, [])
