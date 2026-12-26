import itertools
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import MagicMock, Mock, call

import pytest

from ritmelli import diagnostics
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.calls_test import Told
from ritmelli.ports.ffmpeg import run
from ritmelli.ports.ffmpeg.run import FfmpegFailed
from ritmelli.ports.ffmpeg.run_test import FFMPEG, FORBIDDEN, exited, of_ffmpeg, told
from ritmelli.ports.ffmpeg.tuning import EXIT_S
from ritmelli.ports.process import child as process
from ritmelli.ports.process.child_exit_test import KILLED, PYTHON, WORKS_ON
from ritmelli.reports.allowlist_test import SECRETS

STREAM = f"https://127.0.0.1/{SECRETS}"
NOT_A_SOUND = 0xBEBBB1B7
TOO_MANY_REQUESTS = 3335375624
UNAVAILABLE = 2812791304
GONE = 2812791560


def dying() -> Mock:
    """An ffmpeg that broke, whose exit code comes only after the first look at it."""
    opened = Mock(stdout=BytesIO())
    opened.poll.side_effect = itertools.chain([None], itertools.repeat(183))
    return opened


def test_a_decoder_that_failed_or_gave_no_sound_is_told_with_the_http_code_it_got(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ended(
        code: int | None,
        frames: int = 0,
        cause: process.Cause | None = None,
        block: int = RATE,
    ) -> tuple[list[int | None], list[Record]]:
        """The exit code in the error of the last read, if any, and what was told."""
        child = exited(bytes(frames * run.FRAME_BYTES), code, cause)
        monkeypatch.setattr(run, "spawn", Mock(return_value=child))
        decoder = run.decoder(FFMPEG)(STREAM, 0.0)
        try:
            while decoder.read(block) is not None:
                pass
        except FfmpegFailed as error:
            return [error.returncode], told(recorded)
        return [], told(recorded)

    def failed(code: int, **numbers: float) -> tuple[list[int], list[Record]]:
        return [code], [of_ffmpeg(exit=code, streaming=True, **numbers)]

    assert ended(FORBIDDEN) == failed(FORBIDDEN, http=403, frames=0)
    assert ended(TOO_MANY_REQUESTS) == failed(TOO_MANY_REQUESTS, http=429, frames=0)
    assert ended(UNAVAILABLE) == failed(UNAVAILABLE, frames=0)
    assert ended(GONE) == failed(GONE, frames=0)
    assert ended(0xFFFFFFFB, 3 * RATE) == failed(0xFFFFFFFB, frames=RATE)
    assert ended(1, 1) == failed(1, frames=1)
    assert ended(1, 3 * BLOCK, block=BLOCK) == failed(1, frames=3 * BLOCK)
    assert ended(1, RATE + BLOCK, block=BLOCK) == failed(1, frames=RATE)
    assert ended(1, RATE + 1, block=RATE + 1) == failed(1, frames=RATE)
    late = of_ffmpeg(late=1, frames=1, streaming=True)
    assert ended(None, 1) == ([None], [late])
    assert ended(0) == ([], [of_ffmpeg(exit=0, frames=0, streaming=True)])
    assert ended(0, 1) == ([], [])
    assert ended(1, cause="app") == ([1], [])
    assert ended(None, cause="app") == ([None], [])


def test_the_error_of_a_waveform_is_a_known_failure_with_the_exit_code(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    spawn = Mock(return_value=exited(b"", NOT_A_SOUND))
    monkeypatch.setattr(run, "spawn_below_normal", spawn)
    text = f"^ffmpeg did not exit with code 0: {NOT_A_SOUND}$"
    with pytest.raises(FfmpegFailed, match=text) as failed:
        run.waveform_decoder(FFMPEG)("a.webm").read(1)
    fault = diagnostics.described(failed.value, "waveform")
    known = (fault["opens"], fault["fault"]["numbers"])
    assert known == (False, {"exit": NOT_A_SOUND})
    drawn = {"exit": NOT_A_SOUND, "frames": 0, "streaming": False, "draws_waveform": 1}
    assert told(recorded) == [of_ffmpeg(**drawn)]


@pytest.mark.timeout(10)
def test_a_stream_with_no_sound_in_time_is_told_as_frozen(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    spawn = Mock(return_value=process.spawn([PYTHON, "-c", WORKS_ON]))
    monkeypatch.setattr(run, "spawn", spawn)
    monkeypatch.setattr(run, "FREEZE_S", 0.2)
    with pytest.raises(FfmpegFailed):
        run.decoder(FFMPEG)(STREAM, 0.0).read(1)
    assert 0.1 < recorded[0]["numbers"]["seconds"] < 5
    frozen = of_ffmpeg(exit=KILLED, frozen=1, frames=0, streaming=True)
    assert told(recorded) == [frozen]


def test_an_ffmpeg_that_died_while_the_app_wrote_to_it_is_told_with_its_own_code(
    recorded: Told, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    file, closed = tmp_path / "audio.webm", Event()
    file.write_bytes(b"sound")
    opened = dying()
    opened.stdin.write.side_effect = OSError
    opened.stdin.close.side_effect = closed.set
    monkeypatch.setattr(process, "terminate", Mock())
    monkeypatch.setattr(run, "spawn", Mock(return_value=process.Child(opened)))
    decoder = run.decoder(FFMPEG)(Growing(str(file)), 0.0)
    assert closed.wait(1)
    with pytest.raises(FfmpegFailed):
        decoder.read(1)
    decoder.close()
    assert told(recorded) == [of_ffmpeg(exit=183, frames=0, streaming=True)]


def test_a_skip_that_comes_once_the_sound_ended_does_not_hide_why_or_when_it_ended(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock, waits = Mock(return_value=10.0), list[float]()
    monkeypatch.setattr(run.time, "monotonic", clock)
    opened = dying()
    child = process.Child(opened)

    def skipped(timeout: float) -> None:
        waits.append(timeout)
        clock.return_value = 12.5
        child.kill()

    opened.wait.side_effect = skipped
    monkeypatch.setattr(process, "terminate", Mock())
    monkeypatch.setattr(run, "spawn", Mock(return_value=child))
    with pytest.raises(FfmpegFailed):
        run.decoder(FFMPEG)(STREAM, 0.0).read(1)
    assert (waits, recorded[0]["numbers"]["seconds"]) == ([EXIT_S], 2.5)
    assert told(recorded) == [of_ffmpeg(exit=183, frames=0, streaming=True)]


def test_a_cancel_holds_before_its_measure_starts_and_reaches_no_other_of_the_file(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    thread, spawn, terminate, done = Mock(), Mock(), Mock(), Mock()
    monkeypatch.setattr(run.threading, "Thread", thread)
    monkeypatch.setattr(run, "spawn_below_normal_with_stderr", spawn)
    monkeypatch.setattr(process, "terminate", terminate)
    loudness = run.FileLoudness(FFMPEG)
    cancels = [loudness.measure("gone.webm", done) for _ in range(4)]
    starts = [each.kwargs["target"] for each in thread.call_args_list]
    cancels[0]()
    starts[0]()
    turns = itertools.chain([cancels[3]], itertools.repeat(Mock()))
    lock = MagicMock()
    lock.__enter__.side_effect = lambda: next(turns)()
    monkeypatch.setattr(loudness, "_lock", lock)
    starts[3]()
    assert lock.__enter__.call_count == 2
    assert (spawn.mock_calls, done.mock_calls, recorded) == ([], [call(None)] * 2, [])
    opened = [exited(b"", None), exited(b"", None)]
    spawn.side_effect = opened
    starts[1]()
    starts[2]()
    cancels[1]()
    assert terminate.mock_calls == [call(opened[0].pid)]
