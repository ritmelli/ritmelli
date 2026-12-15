import struct

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio import live_input
from ritmelli.audio.live_input import SIZE, LiveInput
from ritmelli.audio.messages import BLOCK, RATE


def buffer(written: int, read: int = 0) -> NDArray[np.uint8]:
    memory = np.zeros(SIZE, np.uint8)
    struct.pack_into("<4sIIIqqQ", memory, 0, b"RLIV", 1, 48000, 96000, written, read, 7)
    return memory


def test_refuses_another_format_before_consuming_any_audio() -> None:
    memory = buffer(1)
    memory[:4] = 0
    with pytest.raises(
        ValueError,
        match=r"^live input has magic 0x0, version 1, rate 48000 and 96000 frames$",
    ):
        LiveInput(memory)
    for field in (1, 2, 3):
        memory = buffer(1)
        memory.view("<u4")[field] += 1
        with pytest.raises(ValueError):
            LiveInput(memory)


def test_reads_across_the_end_and_releases_only_the_frames_copied() -> None:
    memory = buffer(96003, 95998)
    data = memory[40:].view("<f4")
    data[-2:], data[:3] = [0.1, 0.2], [0.3, 0.4, 0.5]
    live = LiveInput(memory)
    first = live.take(3)
    assert struct.unpack_from("<q", memory, 24) == (96001,)
    data[0] = 0
    np.testing.assert_array_equal(first, np.array([0.1, 0.2, 0.3], np.float32))
    np.testing.assert_array_equal(live.take(3), np.array([0.4, 0.5, 0], np.float32))
    assert struct.unpack_from("<q", memory, 24) == (96003,)
    assert not live.take(3).any()


def test_a_stopped_beat_discards_the_queue_even_when_speech_remains(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 1.0
    monkeypatch.setattr(live_input, "monotonic", lambda: now)
    memory = buffer(4)
    memory[40:].view("<f4")[:5] = [1, 2, 3, 4, 5]
    live = LiveInput(memory)
    now = 1.49
    assert live.take(1).tolist() == [1]
    now = 1.5
    assert live.take(1).tolist() == [0]
    assert struct.unpack_from("<q", memory, 24) == (4,)
    struct.pack_into("<q", memory, 16, 5)
    struct.pack_into("<Q", memory, 32, 8)
    assert live.take(2).tolist() == [5, 0]


def test_one_second_written_at_once_plays_in_full_while_the_beat_moves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 0.0
    monkeypatch.setattr(live_input, "monotonic", lambda: now)
    memory = buffer(RATE)
    samples = np.arange(RATE, dtype=np.float32) / RATE
    memory[40:].view("<f4")[:RATE] = samples
    live = LiveInput(memory)
    for index, expected in enumerate(samples.reshape(-1, BLOCK)):
        now = index / 100
        struct.pack_into("<Q", memory, 32, 7 + index // 2)
        np.testing.assert_array_equal(live.take(BLOCK), expected, strict=True)
    assert struct.unpack_from("<q", memory, 24) == (RATE,)
