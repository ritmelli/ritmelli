import json

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.transition.fade_plan_test import FRAMES, SAMPLE_RATE
from ritmelli.diagnostics.calls_test import Told
from ritmelli.ports.analysis import child
from ritmelli.ports.analysis.child_stream_test import asked, clicks, smaller_blocks
from ritmelli.ports.analysis.child_test import stereo
from ritmelli.ports.analysis.tuning import END_READ_S

START_S = 25
HALF_A_BLOCK = FRAMES // 2


def run_child(
    monkeypatch: pytest.MonkeyPatch, frames: int, duration: float | None
) -> None:
    audio: NDArray[np.float32] = stereo(clicks(START_S))[:frames]
    request = {"stream": "one.webm", "ffmpeg": "ffmpeg", "duration": duration}
    asked(monkeypatch, request, None, audio)
    assert child.main([]) == 0


def ends_with(frames: int) -> float:
    return START_S + END_READ_S - frames / SAMPLE_RATE


@pytest.mark.parametrize(
    ("frames", "duration"),
    [
        (0, None),
        (0, 60.0),
        (START_S * SAMPLE_RATE, ends_with(0)),
        (START_S * SAMPLE_RATE, ends_with(HALF_A_BLOCK)),
    ],
    ids=["whole file", "start", "end", "half a block at the end"],
)
def test_a_sound_that_did_not_come_is_a_known_failure_and_never_an_empty_answer(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    recorded: Told,
    frames: int,
    duration: float | None,
) -> None:
    smaller_blocks(monkeypatch)
    run_child(monkeypatch, frames, duration)
    answer = {"error": "NoAudio: ffmpeg gave no audio to measure"}
    assert json.loads(capsys.readouterr().out) == answer
    told = [(each["where"], each["fault"]["type"], each["opens"]) for each in recorded]
    assert told == [("analyze", "NoAudio", False)]


def test_a_sound_of_one_frame_over_half_a_block_is_answered_with_no_tempo(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], recorded: Told
) -> None:
    smaller_blocks(monkeypatch)
    for duration in (None, 2.0):
        run_child(monkeypatch, HALF_A_BLOCK + 1, duration)
        answer = json.loads(capsys.readouterr().out)
        assert answer == {"lufs": None, "start": None, "end": None}
    assert recorded == []


def test_a_defect_in_the_tempo_of_a_sound_that_came_still_opens_a_report(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], recorded: Told
) -> None:
    def broken(*_: object) -> None:
        raise ValueError("need at least one array to concatenate")

    smaller_blocks(monkeypatch)
    monkeypatch.setattr(child, "long_grid", broken)
    run_child(monkeypatch, START_S * SAMPLE_RATE, START_S)
    assert json.loads(capsys.readouterr().out)["error"].startswith("ValueError: ")
    told = [(each["fault"]["type"], each["opens"]) for each in recorded]
    assert told == [("ValueError", True)]
