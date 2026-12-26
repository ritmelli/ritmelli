import contextlib
import itertools
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest

from ritmelli import diagnostics
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import RATE
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.calls_test import Told
from ritmelli.ports.ffmpeg import run
from ritmelli.ports.ffmpeg.run import FfmpegFailed
from ritmelli.ports.ffmpeg.run_test import FFMPEG, exited, of_ffmpeg, told
from ritmelli.ports.process import child as process
from ritmelli.ports.process.child_exit_test import KILLED, PYTHON, WORKS_ON
from ritmelli.reports.allowlist_test import SECRETS

STREAM = f"https://127.0.0.1/{SECRETS}"
FORBIDDEN = 3436169992
NOT_A_SOUND = 0xBEBBB1B7


def dying() -> Mock:
    """An ffmpeg that broke, whose exit code comes only after the first look at it."""
    opened = Mock(stdout=BytesIO())
    opened.poll.side_effect = itertools.chain([None], itertools.repeat(183))
    return opened


def test_a_decoder_that_failed_or_gave_no_sound_is_told_with_the_http_code_it_got(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ended(
        code: int | None, frames: int = 0, cause: process.Cause | None = None
    ) -> list[Record]:
        child = exited(bytes(frames * run.FRAME_BYTES), code, cause)
        monkeypatch.setattr(run, "spawn", Mock(return_value=child))
        decoder = run.decoder(FFMPEG)(STREAM, 0.0)
        with contextlib.suppress(FfmpegFailed):
            while decoder.read(RATE) is not None:
                pass
        return told(recorded)

    refused = of_ffmpeg(exit=FORBIDDEN, http=403, frames=0, streaming=True)
    assert ended(FORBIDDEN) == [refused]
    broken = of_ffmpeg(exit=0xFFFFFFFB, frames=48000, streaming=True)
    assert ended(0xFFFFFFFB, 3 * RATE) == [broken]
    assert ended(1, 1) == [of_ffmpeg(exit=1, frames=1, streaming=True)]
    assert ended(None, 1) == [of_ffmpeg(late=1, frames=1, streaming=True)]
    assert ended(0) == [of_ffmpeg(exit=0, frames=0, streaming=True)]
    assert ended(0, 1) == ended(1, cause="app") == ended(None, cause="app") == []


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


@pytest.mark.timeout(10)
def test_an_ffmpeg_that_a_skip_ends_in_the_middle_of_a_read_is_not_told(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    spawn = Mock(return_value=process.spawn([PYTHON, "-c", WORKS_ON]))
    monkeypatch.setattr(run, "spawn", spawn)
    decoder = run.decoder(FFMPEG)(STREAM, 0.0)
    with ThreadPoolExecutor() as pool:
        stuck = pool.submit(decoder.read, 1)
        decoder.close()
        assert isinstance(stuck.exception(5), FfmpegFailed)
    assert recorded == []


def test_an_ffmpeg_that_died_while_the_app_wrote_to_it_is_told_with_its_own_code(
    recorded: Told, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    file, closed = tmp_path / "audio.webm", Event()
    file.write_bytes(b"sound")
    opened = dying()
    opened.stdin.write.side_effect = BrokenPipeError
    opened.stdin.close.side_effect = closed.set
    monkeypatch.setattr(process, "terminate", Mock())
    monkeypatch.setattr(run, "spawn", Mock(return_value=process.Child(opened)))
    decoder = run.decoder(FFMPEG)(Growing(str(file)), 0.0)
    assert closed.wait(1)
    with pytest.raises(FfmpegFailed):
        decoder.read(1)
    decoder.close()
    assert told(recorded) == [of_ffmpeg(exit=183, frames=0, streaming=True)]


def test_a_skip_that_comes_once_the_sound_ended_does_not_hide_why_it_ended(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = dying()
    child = process.Child(opened)

    def skipped(_timeout: float) -> None:
        child.kill()

    opened.wait.side_effect = skipped
    monkeypatch.setattr(process, "terminate", Mock())
    monkeypatch.setattr(run, "spawn", Mock(return_value=child))
    with pytest.raises(FfmpegFailed):
        run.decoder(FFMPEG)(STREAM, 0.0).read(1)
    assert told(recorded) == [of_ffmpeg(exit=183, frames=0, streaming=True)]
