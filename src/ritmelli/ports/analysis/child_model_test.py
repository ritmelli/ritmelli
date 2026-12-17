import io
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.beat.downbeat import Downbeat
from ritmelli.audio.feeder import OpenDecoder
from ritmelli.audio.transition.beat_plan_test import tone
from ritmelli.audio.transition.fade_plan_test import STRIDE
from ritmelli.audio.transition.model_plan_test import Beats
from ritmelli.ports.analysis import child
from ritmelli.ports.analysis.child_stream_test import clicks, seeking, smaller_blocks
from ritmelli.ports.analysis.child_test import stereo

MODEL = "downbeat.onnx"


def hum(seconds: int) -> NDArray[np.float64]:
    return np.tile(tone(1.0, 0.1)[::STRIDE], seconds)


def run_child(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    audio: NDArray[np.float32],
    request: dict[str, object],
) -> tuple[dict[str, float | None], list[Path | None]]:
    opened_models: list[Path | None] = []

    def fake_decoder(_ffmpeg: Path) -> OpenDecoder:
        return seeking(audio, [])

    def fake_open(path: Path | None) -> Downbeat | None:
        opened_models.append(path)
        return Beats(0.6, 0.1)

    smaller_blocks(monkeypatch)
    monkeypatch.setattr(child, "decoder", fake_decoder)
    monkeypatch.setattr(child, "open_downbeat", fake_open)
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"{json.dumps(request)}\n"))
    assert child.main([]) == 0
    return json.loads(capsys.readouterr().out), opened_models


@pytest.mark.parametrize(
    ("firm_start", "expected"),
    [(True, (120.0, 100.0)), (False, (100.0, 120.0))],
)
def test_a_stream_with_one_unsteady_side_opens_the_model_and_firms_it(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    firm_start: bool,
    expected: tuple[float, float],
) -> None:
    parts = (clicks(25), hum(30)) if firm_start else (hum(25), clicks(30))
    request: dict[str, object] = {
        "stream": "https://example.com/v",
        "ffmpeg": "ffmpeg.exe",
        "duration": 55.0,
        "downbeat": MODEL,
    }
    answer, opened = run_child(monkeypatch, capsys, stereo(*parts), request)
    assert opened == [Path(MODEL)]
    assert (answer["start"], answer["end"]) == pytest.approx(expected, abs=0.05)


def test_a_file_with_two_unsteady_sides_opens_the_model_once(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    audio = stereo(hum(30))
    request: dict[str, object] = {
        "stream": "one.flac",
        "ffmpeg": "ffmpeg.exe",
        "downbeat": MODEL,
    }
    answer, opened = run_child(monkeypatch, capsys, audio, request)
    assert opened == [Path(MODEL)]
    assert (answer["start"], answer["end"]) == pytest.approx((100.0, 100.0), abs=0.05)


def test_a_track_with_two_firm_sides_never_opens_the_model(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    audio = stereo(clicks(30))
    request: dict[str, object] = {
        "stream": "one.flac",
        "ffmpeg": "ffmpeg.exe",
        "downbeat": MODEL,
    }
    answer, opened = run_child(monkeypatch, capsys, audio, request)
    assert opened == []
    assert (answer["start"], answer["end"]) == pytest.approx((120.0, 120.0), abs=0.05)


def test_an_unsteady_track_with_no_model_path_leaves_tempos_empty(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    audio = stereo(hum(30))
    request: dict[str, object] = {
        "stream": "one.flac",
        "ffmpeg": "ffmpeg.exe",
        "downbeat": None,
    }
    answer, opened = run_child(monkeypatch, capsys, audio, request)
    assert opened == []
    assert (answer["start"], answer["end"]) == (None, None)
