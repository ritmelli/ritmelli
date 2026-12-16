from collections.abc import Sequence
from dataclasses import astuple

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.beat import grid, onsets, period
from ritmelli.audio.core import splice as buffer
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.feeder import Kept
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.stretch import stretch
from ritmelli.audio.stretch.stretch_test import CLICK
from ritmelli.audio.transition import (
    beat_plan,
    ending,
    handover,
    planner,
    render,
)
from ritmelli.audio.transition import (
    beats as tempo,
)
from ritmelli.audio.transition.beat_plan_test import (
    CLICKS,
    SECO,
    beats_off_the_grid,
    decoded,
    goes_on,
    music,
    tone,
)
from ritmelli.audio.transition.beat_plan_test import no_rubber_band as no_rubber_band
from ritmelli.audio.transition.planner import Planned, plan
from ritmelli.audio.transition.planner_test import GENERATION, played
from ritmelli.audio.tuning import SPLICE_BLOCKS


def bass(seconds: float) -> NDArray[np.float64]:
    return 0.1 * np.sin(2 * np.pi * 90 * np.arange(round(seconds * RATE)) / RATE)


def faded(x: NDArray[np.float64], at: float, db_s: float) -> NDArray[np.float64]:
    after = np.maximum(np.arange(len(x)) / RATE - at, 0.0)
    return x * 10 ** ((-6.0 * (after > 0) - db_s * after) / 20)


def quiet(x: NDArray[np.float64], bpm: float, beats: int) -> NDArray[np.float64]:
    y = x.copy()
    y[: round((0.1 + beats * 60 / bpm) * RATE) - 96] *= 10 ** (-30 / 20)
    return y


def heard(x: NDArray[np.float32], hz: float) -> float:
    wave = np.exp(-2j * np.pi * hz * np.arange(len(x)) / RATE)
    return 4 * float(abs(np.sum(wave * x * np.hanning(len(x))))) / (len(x) - 1)


def kept_low(hz: float) -> float:
    return 1 / (1 + (180 / hz) ** 4)


def clicks(
    at_block: int, splice: NDArray[np.float32], beats: Sequence[float]
) -> list[float]:
    found: list[float] = []
    for beat in beats:
        near = round(beat * RATE) - at_block * BLOCK - 2400
        peak = near + int(np.argmax(np.abs(splice[near : near + 4800])))
        found.append((at_block * BLOCK + peak - len(CLICK) // 2) / RATE)
    return found


def both(out: Kept, into: Kept) -> list[tuple[Planned, NDArray[np.float32]]]:
    sides: list[tuple[Planned, NDArray[np.float32]]] = []
    for gains in ((0.0, -1000.0), (-1000.0, 0.0)):
        splice = Splice(3600)
        planned = plan(out, gains[0], into, gains[1], splice, GENERATION)
        assert isinstance(planned, Planned)
        sides.append((planned, played(splice)[0]))
    return sides


STRIDE = 16
SAMPLE_RATE = RATE // STRIDE
FRAMES = BLOCK // STRIDE


def fewer_samples(monkeypatch: pytest.MonkeyPatch, *tracks: Kept) -> list[Kept]:
    for module in (beat_plan, planner, render, stretch, handover):
        monkeypatch.setattr(module, "RATE", SAMPLE_RATE)
        monkeypatch.setattr(module, "BLOCK", FRAMES)
    monkeypatch.setattr(buffer, "BLOCK", FRAMES)
    monkeypatch.setattr(ending, "RATE", SAMPLE_RATE)
    monkeypatch.setattr(tempo, "RATE", SAMPLE_RATE)
    smaller_windows(monkeypatch)
    return [
        track._replace(blocks=[x[::STRIDE] for x in track.blocks]) for track in tracks
    ]


def smaller_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    for detector in (grid, onsets, period):
        monkeypatch.setattr(detector, "HOP", int(detector.HOP) // STRIDE)
    monkeypatch.setattr(onsets, "FFT_SIZE", int(onsets.FFT_SIZE) // STRIDE)


def whole_frames(
    x: NDArray[np.float32], at: NDArray[np.float64]
) -> NDArray[np.float32]:
    return np.take(x, at.astype(np.int64), axis=0)


OUT = decoded(faded(music(38.0, 100.0, 0.5, 0.1, CLICKS) + bass(38.0), 30.5, 6.0))
NEXT = decoded(music(40.0, 102.5, 0.1, 0.1, CLICKS) + bass(40.0))
INTRO = decoded(quiet(music(40.0, 102.5, 0.1, 0.1, CLICKS) + bass(40.0), 102.5, 13))
LONG_INTRO_BPM = 81 / 0.9505
OUT_AT_81 = decoded(faded(music(48.0, 81.0, 0.5, 0.1, CLICKS), 0.5 + 50 * 60 / 81, 6.0))
LONG_INTRO = decoded(
    quiet(music(75.0, LONG_INTRO_BPM, 0.1, 0.1, CLICKS), LONG_INTRO_BPM, 33)
)


def test_the_next_track_puts_its_beats_on_those_of_a_fade_out() -> None:
    splice = Splice(3600)
    silent = [np.zeros_like(NEXT.blocks[0])] * 7
    later = NEXT._replace(blocks=[*silent, *NEXT.blocks])
    planned = plan(OUT, -1000.0, later, 0.0, splice, GENERATION)
    assert isinstance(planned, Planned)
    audio = played(splice)[0]
    beats = [30.5 + 0.6 * n for n in range(4)]
    assert clicks(planned.at_block, audio, beats) == pytest.approx(beats, abs=0.005)
    p = planned.plan
    assert p.beat and p.grid_out and p.grid_in and p.fade_in == p.hold_out
    assert p.bass == (p.hold_out, p.full_at)
    shape = (p.speed, p.held, p.ramp, p.fade_out, p.hold_out, p.in_level, p.full_at)
    assert shape == pytest.approx((0.9756, 2.4, 24.21, 2.41, 0.0, 0.5, 0.3), abs=0.01)
    assert astuple(p.grid_out) == pytest.approx(
        (100, 0.6, 26.86, 12.83, 32.83), abs=0.05
    )
    assert astuple(p.grid_in) == pytest.approx(
        (102.5, 0.5854, 0.13, 0.07, 20.07), abs=0.05
    )
    assert p.start == pytest.approx(0.07)
    assert beats_off_the_grid(p) == pytest.approx(0.0, abs=1e-6)


def test_a_quiet_intro_comes_in_12_beats_before_the_swap_at_half_its_level() -> None:
    [(_, a), (planned, b)] = both(OUT, INTRO)
    p = planned.plan
    assert 30.5 - 7.5 - 0.01 <= p.at <= 30.5 - 7.2 and p.start == pytest.approx(0.66)
    assert clicks(planned.at_block, b, [30.5]) == pytest.approx([30.5], abs=0.005)
    goes_on(INTRO, planned, b)
    swap, full = round(p.hold_out * RATE), round(p.full_at * RATE)
    intro = 0.1 * 10 ** (-30 / 20) * kept_low(300 * p.speed)
    gains = (
        heard(a[: swap // 2], 300.0) / 0.1,
        heard(b[swap - RATE // 4 : swap], 300 * p.speed) / intro,
        heard(b[full : full + RATE // 4], 300 * p.speed) / 0.1,
    )
    assert gains == pytest.approx((1.0, 0.5, 1.0), abs=0.01)


def test_below_180_hz_one_track_plays_at_a_time_out_of_the_bass_swap() -> None:
    (planned, a), (_, b) = both(OUT, INTRO)
    p = planned.plan
    assert p.bass
    swap, full = (round(at * RATE) for at in p.bass)
    windows = [slice(swap - RATE, swap), slice(full, full + RATE)]
    lows = [
        [heard(side[w], 90 * speed) / heard(side[w], 300 * speed) for w in windows]
        for side, speed in ((a, 1.0), (b, p.speed))
    ]
    out_low = kept_low(90) / kept_low(300)
    in_low = kept_low(90 * p.speed) / kept_low(300 * p.speed)
    assert lows == [
        pytest.approx([1, out_low], rel=0.01),
        pytest.approx([in_low, 1], rel=0.01),
    ]


def test_the_longest_dj_entry_at_0_95_and_its_return_fit_the_splice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("ritmelli.audio.stretch.stretch.vinyl", whole_frames)
    out, into = fewer_samples(monkeypatch, OUT_AT_81, LONG_INTRO)
    splice = Splice(int(SPLICE_BLOCKS))
    planned = plan(out, 0.0, into, 0.0, splice, GENERATION)
    assert isinstance(planned, Planned) and len(played(splice)[0]) > 7500 * FRAMES
    p = planned.plan
    assert p.beat and (p.hold_out, p.ramp) == pytest.approx((23.5, 49.7), abs=0.1)


@pytest.mark.parametrize(
    ("into", "level"),
    [
        (decoded(quiet(music(40.0, 103.0, 0.1, 0.1, CLICKS), 103.0, 13)), 0.5),
        (decoded(quiet(tone(40.0, 0.3), 100.0, 13)), 1.0),
    ],
)
def test_a_hard_ending_brings_a_quiet_intro_on_a_beat_in_under_it(
    into: Kept, level: float
) -> None:
    planned = plan(SECO, 0.0, into, 0.0, Splice(4000), GENERATION)
    assert isinstance(planned, Planned)
    assert (planned.plan.beat, planned.plan.in_level) == (True, level)
