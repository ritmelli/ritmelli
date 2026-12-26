import math
from typing import NamedTuple

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.raw_voice.gate import Gate, RawBlock
from ritmelli.audio.raw_voice.tuning import RAW_DISCARD_S, RAW_HOLD_S

LOOK_S = 1 / 128
HOLD = math.ceil(RAW_HOLD_S / LOOK_S)
DISCARD = math.ceil(RAW_DISCARD_S / LOOK_S)
FIRST = DISCARD + 1 + HOLD
NOTHING = np.zeros(0, np.float32)


class Seen(NamedTuple):
    permission: int = 7
    target: int = 25684882
    app_ms: int = 0
    voice_ms: int = 0
    source: tuple[int, ...] = (3, 9)
    stranger: bool = False
    whole: bool = True
    rate: int = 48000
    pcm: NDArray[np.float32] = NOTHING


OPEN = Seen()


def said(look: int) -> NDArray[np.float32]:
    return np.arange(look * 480, look * 480 + 480, dtype=np.float32)


def hear(
    gate: Gate, start: int, end: int, seen: Seen = OPEN
) -> list[tuple[int, RawBlock]]:
    """Floats hold each multiple of LOOK_S exactly, so no rounding picks the look that
    gives a block. A gate that opens at look 0 gives the first one at look FIRST."""
    return [
        (look, block)
        for look in range(start, end)
        for block in gate.take(look * LOOK_S, seen._replace(pcm=said(look)), None)
    ]


def test_the_voice_comes_out_whole_after_the_hold_and_without_its_start() -> None:
    gate = Gate()
    assert hear(gate, -DISCARD - 2, 0) == []
    both = np.concatenate((said(1), said(2)))
    for look, pcm in ((0, said(0)), (1, NOTHING), (2, both)):
        assert gate.take(look * LOOK_S, Seen(pcm=pcm), None) == ()
    assert hear(gate, 3, 20) == []
    [first] = gate.take(0.15, OPEN, None)
    blocks = [first, *gate.take(23 * LOOK_S, OPEN, None)]
    assert [(block.start, len(block.pcm)) for block in blocks] == [
        (0, 480),
        (480, 960),
        (1440, 480),
    ]
    voice = np.concatenate([block.pcm for block in blocks])
    assert voice.tolist() == list(range(4 * 480))


@pytest.mark.parametrize("rate", [48000, 24000])
def test_a_block_the_filter_kept_past_the_discard_never_comes_out(rate: int) -> None:
    gate, seen = Gate(), Seen(rate=rate)
    full = int(RAW_DISCARD_S * rate) // 480
    back = DISCARD + 1
    assert hear(gate, -1, full, seen) == []
    for look in range(full, back):
        gate.take(look * LOOK_S, seen._replace(voice_ms=94), None)
    for look, frames in ((back, 479), (back + 1, 1)):
        gate.take(look * LOOK_S, seen._replace(pcm=said(look)[:frames]), None)
    [(look, first)] = hear(gate, back + 2, back + 2 + HOLD + 1, seen)
    assert (look, first.start, first.pcm[0]) == (back + 2 + HOLD, 0, (back + 2) * 480)


def test_another_permission_microphone_rate_or_source_starts_a_generation() -> None:
    for changed in (
        Seen(permission=8),
        Seen(target=9),
        Seen(rate=44100),
        Seen(source=(3, 10)),
    ):
        gate = Gate()
        assert hear(gate, -1, FIRST) == []
        [(look, first)] = hear(gate, FIRST, 2 * FIRST + 1, changed)
        assert (look, *first[:3]) == (2 * FIRST, 2, 0, changed.rate)
