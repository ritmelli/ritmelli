from collections.abc import Sequence
from dataclasses import astuple
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.beat import grid
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.feeder import Kept
from ritmelli.audio.messages import RATE
from ritmelli.audio.stretch.stretch_test import CLICK
from ritmelli.audio.transition.beat_plan_test import BEAT, CLICKS, decoded, music
from ritmelli.audio.transition.beat_plan_test import no_rubber_band as no_rubber_band
from ritmelli.audio.transition.fade_plan_test import (
    OUT,
    STRIDE,
    bass,
    heard,
    kept_low,
    quiet,
    smaller_windows,
    whole_frames,
)
from ritmelli.audio.transition.planner import Planned, plan
from ritmelli.audio.transition.planner_test import GENERATION
from ritmelli.audio.transition.stretched_beat_test import swayed
from ritmelli.audio.transition.tuning import PHASE_MIN_S
from ritmelli.audio.tuning import SPLICE_BLOCKS

Bent = tuple[int, list[NDArray[np.float32]], list[float]]
CAPACITY = int(SPLICE_BLOCKS)
NEXT_94 = decoded(music(60.0, 94.0, 0.1, 0.1, CLICKS) + bass(60.0))
NEXT_106 = decoded(music(56.0, 106.0, 0.1, 0.1, CLICKS))
SECO_BASS = decoded(music(36.48, 100.0, 0.5, 0.1, BEAT) + bass(36.48), np.zeros(RATE))
INTRO_94 = decoded(quiet(music(68.0, 94.0, 0.1, 0.1, CLICKS) + bass(68.0), 94.0, 13))


def accept(*_: object) -> bool:
    return True


def peaks(x: NDArray[np.float32], targets: Sequence[float]) -> list[float]:
    return [
        (near + int(np.argmax(np.abs(x[near : near + 4800]))) - len(CLICK) // 2) / RATE
        for target in targets
        for near in (round(target * RATE) - 2400,)
    ]


def aligned(planned: Planned, b: NDArray[np.float32], bend: Bent) -> None:
    p = planned.plan
    step = 0.6 / p.speed_out
    targets = [0.1 / p.speed + n * step for n in range(4)]
    bent = np.concatenate(bend[1][planned.at_block - bend[0] :])[:, 0]
    assert peaks(b, targets) == pytest.approx(peaks(bent, targets), abs=0.005)


def run_one(
    out: Kept, into: Kept, capacity: int = CAPACITY
) -> tuple[Planned, NDArray[np.float32], NDArray[np.float32], Bent]:
    captured: list[Bent] = []

    def take(
        first: int, blocks: Sequence[NDArray[np.float32]], seconds: Sequence[float]
    ) -> bool:
        captured.append((first, list(blocks), list(seconds)))
        return True

    splice = Splice(capacity)
    planned = plan(out, 0.0, into, 0.0, splice, GENERATION, bend=take)
    assert isinstance(planned, Planned) and splice.start(GENERATION)
    a_parts, b_parts = list[NDArray[np.float32]](), list[NDArray[np.float32]]()
    while (mixed := splice.take()) is not None:
        out_part = splice.outgoing[:, 0].copy()
        a_parts.append(out_part)
        b_parts.append(mixed[:, 0] - out_part)
    return planned, np.concatenate(a_parts), np.concatenate(b_parts), captured[-1]


def test_past_5_percent_both_tracks_change_speed_and_beats_align(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("ritmelli.audio.stretch.stretch.pitch_back", swayed)

    smaller_windows(monkeypatch)

    def measured(x: NDArray[np.float32], rate: int) -> grid.BeatGrid:
        return grid.measure(x[::STRIDE], rate // STRIDE)

    def phase(
        x: NDArray[np.float32], rate: int, period: float, near: float
    ) -> tuple[float, float]:
        return grid.phase(x[::STRIDE], rate // STRIDE, period, near)

    monkeypatch.setattr("ritmelli.audio.transition.beat_plan.measure", measured)
    monkeypatch.setattr("ritmelli.audio.transition.beat_plan.phase", phase)

    def short_return(speed: float) -> int:
        return 8 * RATE

    monkeypatch.setattr("ritmelli.audio.stretch.stretch.ramp_frames", short_return)
    monkeypatch.setattr("ritmelli.audio.stretch.stretch.vinyl", whole_frames)
    out = OUT._replace(first=1000)
    planned, a, b, bend = run_one(
        out, NEXT_94._replace(blocks=NEXT_94.blocks[:2000]), 1100
    )
    p = planned.plan
    assert p.beat and p.reason is None and p.grid_out and p.grid_in
    assert (p.speed_out, p.speed) == pytest.approx((0.987, 1.05), abs=0.002)
    assert (p.ramp_out, p.at - p.ramp_out_at) == pytest.approx((13.0, 17.4), abs=0.2)
    assert p.ramp_out_at == bend[2][0]
    assert bend[2][planned.at_block - bend[0]] == p.cross and 0 <= p.at - p.cross < 0.01
    assert bend[1][0][0, 0] == out.blocks[bend[0] - out.first][0, 0]
    assert p.fade_in == p.hold_out and p.in_level == 0.5
    assert p.bass == (p.hold_out, p.full_at)
    step = 0.6 / p.speed_out
    assert (p.full_at - p.hold_out, p.fade_out - p.hold_out) == pytest.approx(
        (step / 2, 4 * step), abs=0.01
    )
    after = slice(round(p.full_at * RATE), round(p.full_at * RATE) + RATE)
    out_low = kept_low(90 * p.speed_out) / kept_low(300 * p.speed_out)
    a_ratio = heard(a[after], 90 * p.speed_out) / heard(a[after], 300 * p.speed_out)
    assert a_ratio == pytest.approx(out_low, rel=0.02)
    assert astuple(p.grid_out) == pytest.approx(
        (100, 0.6, p.grid_out.phase, 22.83, 40.48), abs=0.05
    )
    assert astuple(p.grid_in) == pytest.approx((94, 60 / 94, 0.1, 0.0, 20.0), abs=0.05)
    first_in = p.at + p.speed_out * (p.grid_in.phase - p.start) / p.speed
    beats_off = (first_in - p.grid_out.phase) / p.grid_out.period
    assert beats_off - round(beats_off) == pytest.approx(0.0, abs=1e-3)
    aligned(planned, b, bend)


def test_faster_next_uses_the_8_s_minimum_ramp_and_4_s_phase_excerpt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[int, float, float, float]] = []

    def spied(*args: Any) -> tuple[float, float]:
        found, score = grid.phase(*args)
        calls.append((len(args[0]), args[2], args[3], found))
        return found, score

    monkeypatch.setattr("ritmelli.audio.transition.beat_plan.phase", spied)
    planned, _, b, bend = run_one(OUT, NEXT_106)
    p = planned.plan
    assert p.beat and (p.speed_out, p.speed) == pytest.approx((1.007, 0.95), abs=0.002)
    assert p.ramp_out == pytest.approx(8.0, abs=0.01)
    length, period, near, found = calls[0]
    assert length == calls[1][0] == int(PHASE_MIN_S * RATE)
    assert abs((near - found + period / 2) % period - period / 2) < 0.02
    aligned(planned, b, bend)


def test_hard_ending_with_quiet_intro_at_6_percent_swaps_bass_and_lands() -> None:
    planned, a, b, _ = run_one(SECO_BASS, INTRO_94)
    p = planned.plan
    assert p.beat and p.in_level == 0.5 and p.bass is not None and p.hold_out > 6.0
    assert (p.speed_out, p.speed) == pytest.approx((0.987, 1.05), abs=0.002)
    assert (p.start, p.held) == pytest.approx((0.81, 16 * 0.6 / p.speed_out), abs=0.01)
    swap, full = (round(at * RATE) for at in p.bass)
    before, after = slice(swap - RATE, swap), slice(full, full + RATE)
    in_low = kept_low(90 * p.speed) / kept_low(300 * p.speed)
    a_before = heard(a[before], 90 * p.speed_out) / heard(a[before], 300 * p.speed_out)
    b_before = heard(b[before], 90 * p.speed) / heard(b[before], 300 * p.speed)
    b_after = heard(b[after], 90 * p.speed) / heard(b[after], 300 * p.speed)
    assert [a_before, b_before, b_after] == pytest.approx([1.0, in_low, 1.0], rel=0.05)


@pytest.mark.parametrize(
    "into",
    [
        NEXT_94._replace(blocks=NEXT_94.blocks[:3000]),
        NEXT_94._replace(blocks=[*NEXT_94.blocks[:5380], NEXT_94.blocks[5380][:424]]),
    ],
)
def test_short_b_crosses_by_volume(into: Kept) -> None:
    p_short = plan(OUT, 0.0, into, 0.0, Splice(CAPACITY), GENERATION, bend=accept)
    assert isinstance(p_short, Planned)
    assert (p_short.plan.beat, p_short.plan.reason) == (False, "short_start")


def test_outgoing_ramp_runs_only_with_12_s_of_headroom() -> None:
    called = False

    def record(*_: object) -> bool:
        nonlocal called
        called = True
        return True

    sp = Splice(CAPACITY)
    late = plan(OUT, 0.0, NEXT_94, 0.0, sp, GENERATION, lambda: 1.0, record)
    assert isinstance(late, Planned)
    assert (late.plan.beat, late.plan.reason, called) == (False, None, False)
    at_limit = 0.9233122646198844
    in_time = plan(OUT, 0.0, NEXT_94, 0.0, sp, GENERATION, lambda: at_limit, record)
    assert isinstance(in_time, Planned)
    assert (in_time.plan.beat, in_time.plan.reason, called) == (True, None, True)
