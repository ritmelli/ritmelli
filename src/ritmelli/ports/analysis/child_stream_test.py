import io
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli import diagnostics
from ritmelli.audio.beat import grid, model_grid
from ritmelli.audio.feeder import Decoder, OpenDecoder
from ritmelli.audio.feeder_test import Tape
from ritmelli.audio.transition.fade_plan_test import (
    FRAMES,
    SAMPLE_RATE,
    STRIDE,
    fewer_samples,
)
from ritmelli.diagnostics.calls_test import Told
from ritmelli.ports.analysis import child
from ritmelli.ports.analysis.child_test import music, stereo
from ritmelli.ports.analysis.tuning import ANALYZE_S
from ritmelli.reports.allowlist_test import SECRETS

STREAM = "https://example.com/videoplayback"


def smaller_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    assert (child.RATE, child.BLOCK) == (SAMPLE_RATE * STRIDE, FRAMES * STRIDE)
    fewer_samples(monkeypatch)
    monkeypatch.setattr(child, "RATE", SAMPLE_RATE)
    monkeypatch.setattr(child, "BLOCK", FRAMES)
    monkeypatch.setattr(model_grid, "HOP", grid.HOP)


def clicks(seconds: int) -> NDArray[np.float64]:
    return np.tile(music(1.0, 120.0, 0.1)[::STRIDE], seconds)


class Counted:
    def __init__(self, audio: NDArray[np.float32], seconds: float) -> None:
        self.seconds = seconds
        self.frames = 0
        self.tape = Tape(audio[round(seconds * SAMPLE_RATE) :], None)

    def read(self, frames: int) -> NDArray[np.float32] | None:
        block = self.tape.read(frames)
        self.frames += 0 if block is None else len(block)
        return block

    def close(self) -> None:
        self.tape.close()


def seeking(audio: NDArray[np.float32], opened: list[Counted]) -> OpenDecoder:
    def open_decoder(stream: str, seconds: float) -> Decoder:
        opened.append(Counted(audio, seconds))
        return opened[-1]

    return open_decoder


def reads(opened: list[Counted]) -> list[tuple[float, float, bool]]:
    return [
        (each.seconds, each.frames / SAMPLE_RATE, each.tape.closed.is_set())
        for each in opened
    ]


def asked(
    monkeypatch: pytest.MonkeyPatch,
    request: object,
    said: float | None,
    audio: NDArray[np.float32],
) -> tuple[list[Counted], list[tuple[Path, str, float]]]:
    opened: list[Counted] = []
    probed: list[tuple[Path, str, float]] = []

    def fake_decoder(ffmpeg: Path) -> OpenDecoder:
        return seeking(audio, opened)

    def fake_duration(ffmpeg: Path, stream: str, limit: float) -> float | None:
        probed.append((ffmpeg, stream, limit))
        return said

    monkeypatch.setattr(child, "decoder", fake_decoder)
    monkeypatch.setattr(child, "duration_of", fake_duration)
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"{json.dumps(request)}\n"))
    return opened, probed


@pytest.mark.parametrize(
    ("given", "probed"),
    [
        (240, []),
        (None, [(Path("ffmpeg.exe"), STREAM, ANALYZE_S)]),
        (0, [(Path("ffmpeg.exe"), STREAM, ANALYZE_S)]),
    ],
)
def test_a_stream_of_240_s_is_read_25_s_from_its_start_and_47_s_from_195_s(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    given: float | None,
    probed: list[tuple[Path, str, float]],
) -> None:
    request = {"stream": STREAM, "ffmpeg": "ffmpeg.exe", "duration": given}
    audio = stereo(clicks(240), np.zeros(10 * SAMPLE_RATE))
    smaller_blocks(monkeypatch)
    opened, asked_ffmpeg = asked(monkeypatch, request, 240.0, audio)
    assert child.main([]) == 0
    assert reads(opened) == [(0.0, 25.0, True), (195.0, 47.0, True)]
    assert asked_ffmpeg == probed
    answer = json.loads(capsys.readouterr().out)
    assert answer["lufs"] is None
    assert (answer["start"], answer["end"]) == pytest.approx((120.0, 120.0), abs=0.05)


@pytest.mark.parametrize("said", [None, 0.0])
def test_a_stream_with_no_duration_in_it_fails_and_opens_no_decoder(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    recorded: Told,
    said: float | None,
) -> None:
    request = {"stream": STREAM, "ffmpeg": "ffmpeg.exe"}
    opened, _ = asked(monkeypatch, request, said, stereo(np.zeros(0)))
    assert child.main([]) == 0
    text = "ffmpeg did not open the stream or found no duration in it"
    answer = f'{{"error": "NoStreamDuration: {text}"}}\n'
    assert (capsys.readouterr().out, opened) == (answer, [])
    assert [told["opens"] for told in recorded] == [False]


@pytest.mark.timeout(5)
@pytest.mark.usefixtures("recorded")
def test_a_missing_ffmpeg_tells_the_line_that_failed_and_no_text_of_the_person(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ffmpeg = str(tmp_path / "fulano")
    request = {"stream": " ".join(SECRETS), "ffmpeg": ffmpeg}
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"{json.dumps(request)}\n"))
    diagnostics.to_stderr()
    assert child.main([]) == 0
    out, err = capsys.readouterr()
    assert json.loads(out)["error"].startswith("FileNotFoundError: ")
    kind, _, line = err.partition(" ")
    told = json.loads(line)
    last = [each for each in told["fault"]["frames"] if each["ours"]][-1]
    assert (kind, told["where"], told["opens"]) == ("fault", "analyze", True)
    assert told["fault"]["type"] == "FileNotFoundError"
    assert (last["file"], last["function"]) == ("ports/process/child.py", "_open")
    assert not [secret for secret in SECRETS if secret in err]
