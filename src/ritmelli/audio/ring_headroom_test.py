import re
from collections import deque

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.core.meters import Headroom, Laps, Levels
from ritmelli.audio.lap_test import Render, no_dll
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.ring import (
    RESAMPLER_PHASES,
    RESAMPLER_TAPS,
    Lap,
    held_by_the_filter,
)
from ritmelli.audio.ring_test import NOW, opened
from ritmelli.audio.ring_test import text as text

HELD = {
    0: 0,
    8_000: 767,
    16_000: 383,
    44_100: 139,
    44_101: 1,
    48_000: 0,
    128 * 1024: 127,
}


class Filter:
    def __init__(self, record: NDArray[np.void], rate: int) -> None:
        self.written: NDArray[np.int64] = record["escrito"]
        self.slot = record["leitor"][0][:1]
        self.slot["dono"], self.slot["batida"], self.slot["taxa"] = 1, NOW, rate
        self.rate, self.played = rate, 0

    def read(self, frames: int) -> int:
        ahead, before = (HELD[self.rate] + 1) // 2, self.played
        while self.played < before + frames and self.at() + ahead < self.written[0]:
            self.played += 1
        self.slot["lido"] = self.at() + ahead - HELD[self.rate]
        return self.played - before

    def at(self) -> int:
        return self.played * RATE // self.rate


@pytest.mark.parametrize("rate", [48_000, 44_100, 8_000])
def test_a_filter_that_reads_30_ms_at_once_finds_it_whole_and_counts_as_dry(
    text: str, rate: int
) -> None:
    ring, record = opened(text)
    mic, headroom, frames = Filter(record, rate), Headroom(RATE), rate * 3 // 100
    lap = Lap(
        lambda: (ring, lambda: None),
        Render(),
        Levels(0.85),
        Laps(200),
        headroom,
        deque(),
        lambda: "playing",
        no_dll,
    )
    lap.run(0.0)
    mic.read(frames)
    reads: list[int] = []
    for turn in range(1, 5):
        lap.run(turn * 0.03)
        reads.append(mic.read(frames))
    assert reads == [frames] * 4
    assert headroom.dry_outs == 4


def test_what_the_filter_holds_unplayed_follows_the_numbers_of_its_resampler(
    pytestconfig: pytest.Config,
) -> None:
    source = (pytestconfig.rootpath / "filter/apo/reamostra.h").read_text("utf-8")
    numbers = dict(re.findall(r"constexpr uint32_t (\w+) = (\d+);", source))
    ours = {"BASE": str(RESAMPLER_TAPS), "MAX_FASES": str(RESAMPLER_PHASES)}
    assert ours.items() <= numbers.items()
    assert {rate: held_by_the_filter(rate) for rate in HELD} == HELD


def test_the_reader_with_the_most_left_to_play_counts_and_a_dry_one_counts_0(
    text: str,
) -> None:
    ring, record = opened(text)
    record["escrito"] = 1000
    slots = record["leitor"][0]
    slots["dono"][:2], slots["batida"][:2] = 1, NOW
    slots["taxa"][:2], slots["lido"][:2] = (8_000, RATE), (0, 500)
    assert ring.queued() == 500
    slots["dono"][1], slots["lido"][0] = 0, 1000 - (HELD[8_000] - 1)
    assert ring.queued() == 0


def test_a_write_into_a_full_ring_stops_before_what_the_filter_still_holds(
    text: str,
) -> None:
    ring, record = opened(text)
    mic, data = Filter(record, 8_000), record["dados"][0]
    record["escrito"], mic.slot["lido"] = len(data), 100
    assert ring.write(np.ones((BLOCK, 2), np.float32)) == 100
    assert data[:101, 0].tolist() == [1.0] * 100 + [0.0]
