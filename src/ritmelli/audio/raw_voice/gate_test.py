from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.raw_voice.gate import Gate, RawBlock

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


def said(ms: int) -> NDArray[np.float32]:
    return np.arange(ms * 48 - 480, ms * 48, dtype=np.float32)


def hear(
    gate: Gate, start: int, end: int, seen: Seen = OPEN
) -> list[tuple[int, RawBlock]]:
    return [
        (ms, block)
        for ms in range(start, end, 10)
        for block in gate.take(ms / 1000, seen._replace(pcm=said(ms)), None)
    ]


def test_the_voice_comes_out_whole_after_the_hold_and_without_its_start() -> None:
    gate = Gate()
    heard = hear(gate, -510, 200)
    assert gate.blocked is None
    assert [ms for ms, _ in heard] == [160, 170, 180, 190]
    blocks = [block for _, block in heard]
    assert [block[:3] for block in blocks] == [(1, 480 * i, 48000) for i in range(4)]
    voice = np.concatenate([block.pcm for block in blocks])
    assert voice.tolist() == list(range(4 * 480))


def test_looks_with_no_sound_or_with_two_blocks_leave_no_gap_in_the_count() -> None:
    gate = Gate()
    hear(gate, -510, 10)
    both = np.concatenate((said(20), said(30)))
    for ms, pcm in ((10, said(10)), (20, NOTHING), (30, both)):
        assert gate.take(ms / 1000, Seen(pcm=pcm), None) == ()
    assert hear(gate, 40, 160) == []
    blocks = [*gate.take(0.185, OPEN, None), *gate.take(0.205, OPEN, None)]
    assert [(block.start, len(block.pcm)) for block in blocks] == [
        (0, 480),
        (480, 960),
        (1440, 480),
        (1920, 480),
    ]
    voice = np.concatenate([block.pcm for block in blocks])
    assert voice.tolist() == list(range(5 * 480))


def test_another_permission_microphone_rate_or_source_starts_a_generation() -> None:
    for changed in (
        Seen(permission=8),
        Seen(target=9),
        Seen(rate=44100),
        Seen(source=(3, 10)),
    ):
        gate = Gate()
        assert hear(gate, -510, 100) == []
        heard = hear(gate, 100, 800, changed)
        assert gate.blocked is None
        assert {block.generation for _, block in heard} == {2}
        ms, first = heard[0]
        assert (ms, first.start, first.rate) == (760, 0, changed.rate)
        assert first.pcm.tolist() == said(610).tolist()
