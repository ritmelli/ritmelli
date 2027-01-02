import io
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.beat.grid_test import CLICK
from ritmelli.audio.feeder import Decoder, OpenDecoder
from ritmelli.audio.feeder_test import Tape, opener
from ritmelli.audio.messages import RATE
from ritmelli.ports.analysis import child

Opened = list[tuple[Path, str, float]]


def music(seconds: float, bpm: float, level: float) -> NDArray[np.float64]:
    x = level * np.sin(2 * np.pi * 997 * np.arange(round(seconds * RATE)) / RATE)
    for at in np.round(np.arange(0, seconds, 60 / bpm) * RATE).astype(int):
        x[at : at + len(CLICK)] += level * CLICK[: len(x) - at]
    return x


def faded(x: NDArray[np.float64]) -> NDArray[np.float64]:
    return x * 10 ** (-1.5 * np.arange(len(x)) / len(x))


def stereo(*parts: NDArray[np.float64]) -> NDArray[np.float32]:
    return np.repeat(np.concatenate(parts)[:, None], 2, axis=1).astype(np.float32)


def analyzed(*parts: NDArray[np.float64]) -> dict[str, float | None]:
    return child.analyzed(opener(Tape(stereo(*parts), None)), "one.flac", None)


def asked(monkeypatch: pytest.MonkeyPatch, tape: Tape, request: object) -> Opened:
    opened: Opened = []

    def fake_decoder(ffmpeg: Path) -> OpenDecoder:
        def open_decoder(stream: str, seconds: float) -> Decoder:
            opened.append((ffmpeg, stream, seconds))
            return tape

        return open_decoder

    monkeypatch.setattr(child, "decoder", fake_decoder)
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"{json.dumps(request)}\n"))
    return opened


def test_clicks_at_120_bpm_on_a_tone_at_minus_20_dbfs_read_minus_20_lufs() -> None:
    measured = analyzed(music(30.0, 120.0, 0.1))
    assert measured["lufs"] == pytest.approx(-20.0, abs=0.1)
    tempos = (measured["start"], measured["end"])
    assert tempos == pytest.approx((120.0, 120.0), abs=0.05)


def test_silence_reads_no_loudness_and_no_tempo() -> None:
    assert analyzed(np.zeros(30 * RATE)) == {"lufs": None, "start": None, "end": None}


def test_the_end_is_read_before_a_fade_out_and_up_to_the_end_of_a_hard_ending() -> None:
    body, quiet = music(20.0, 120.0, 0.1), music(20.0, 90.0, 0.008)
    after_a_fade = analyzed(body, faded(music(7.0, 120.0, 0.1)), quiet)["end"]
    after_a_cut = analyzed(body, quiet)["end"]
    assert (after_a_fade, after_a_cut) == pytest.approx((120.0, 90.0), abs=0.05)


def test_the_start_is_read_in_the_first_25_s_and_the_end_in_the_last_45_s() -> None:
    late, fade = music(13.5, 120.0, 0.002), faded(music(7.0, 120.0, 0.1))
    measured = analyzed(late, music(15.0, 120.0, 0.1), fade, music(27.2, 90.0, 0.008))
    assert (measured["start"], measured["end"]) == (None, None)


def test_main_reads_one_request_and_writes_one_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    request = {"stream": "one.flac", "ffmpeg": "ffmpeg.exe", "downbeat": None}
    opened = asked(monkeypatch, Tape(stereo(np.zeros(RATE)), None), request)
    assert child.main([]) == 0
    assert capsys.readouterr().out == '{"lufs": null, "start": null, "end": null}\n'
    assert opened == [(Path("ffmpeg.exe"), "one.flac", 0.0)]


def test_a_file_that_ffmpeg_cannot_open_writes_the_error_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    failed = RuntimeError("ffmpeg did not exit with code 0: 1")
    request = {"stream": "gone.flac", "ffmpeg": "ffmpeg.exe", "downbeat": None}
    asked(monkeypatch, Tape(stereo(np.zeros(0)), failed), request)
    assert child.main([]) == 0
    error = "RuntimeError: ffmpeg did not exit with code 0: 1"
    assert capsys.readouterr().out == f'{{"error": "{error}"}}\n'
