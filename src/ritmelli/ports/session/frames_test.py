from itertools import cycle

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.raw_voice.gate import RawBlock
from ritmelli.ports.session.frames import PART, To24k, pcm_frame, time_frame
from ritmelli.ports.session.relay_test import SHARED


def tone(hz: float, rate: int) -> NDArray[np.float32]:
    """One second."""
    wave = np.sin(2 * np.pi * hz * np.arange(rate) / rate) / 2
    return wave.astype(np.float32)


def turned(voice: NDArray[np.float32], rate: int, *sizes: int) -> NDArray[np.int16]:
    """The voice in blocks of these sizes, over and over."""
    to24k, start, frames = To24k(), 0, [np.zeros(0, np.int16)]
    for size in cycle(sizes):
        if start >= len(voice):
            return np.concatenate(frames)
        block = RawBlock(3, start, rate, voice[start : start + size])
        frames.extend(to24k(block))
        start += size
    raise ValueError("no sizes")


def loudness(hz: float) -> float:
    """In dB. The first frame has the start of the tone, which is a click."""
    heard = turned(tone(hz, 48000), 48000, 480)[480:]
    return 10 * float(np.log10(np.mean(np.square(heard, dtype=np.float64)) + 1e-9))


def test_each_frame_has_the_bytes_of_the_shared_example() -> None:
    shared = {
        each["name"]: bytes.fromhex(each["hex"]) + bytes(each["zeros"])
        for each in SHARED["audio_from_pc"]
    }
    assert shared == {
        "10 ms of sound at 0": pcm_frame(0, np.zeros(240, np.int16)),
        "the clock at 240": time_frame(240),
        "a new generation: drop what is not text yet": PART,
    }


def test_a_tone_keeps_its_pitch_and_its_length_from_any_microphone() -> None:
    for rate in (16000, 44100, 48000, 96000):
        heard = turned(tone(1000, rate), rate, rate // 100)
        assert len(heard) == 24000
        assert np.abs(np.fft.rfft(heard)).argmax() == 1000


def test_what_24_khz_cannot_hold_does_not_fold_back_into_the_voice() -> None:
    voice = loudness(1000)
    for hz in (200, 4000, 9000):
        assert abs(loudness(hz) - voice) < 1
    for hz in (12500, 15000, 23000):
        assert loudness(hz) < voice - 40


def test_blocks_of_any_size_give_the_sound_of_one() -> None:
    noise = np.random.default_rng(5).uniform(-0.9, 0.9, 9600).astype(np.float32)
    for rate in (16000, 44100, 96000):
        whole = turned(noise, rate, len(noise)).astype(np.int32)
        assert len(whole) == 9600 * 24000 // rate // 480 * 480
        for sizes in ((1,), (480,), (7, 1, 1300, 2, 441)):
            assert np.abs(turned(noise, rate, *sizes) - whole).max() <= 1


def test_only_the_next_block_of_the_same_generation_follows() -> None:
    to24k = To24k()
    block = RawBlock(3, 480, 48000, np.zeros(480, np.float32))
    assert not to24k.follows(block)
    to24k(block)
    assert to24k.follows(block._replace(start=960))
    assert not to24k.follows(block._replace(start=961))
    assert not to24k.follows(block._replace(generation=4, start=960))


def test_a_click_keeps_its_shape_and_a_loud_voice_stops_at_full_scale() -> None:
    click = np.zeros(1920, np.float32)
    click[960] = 1
    heard = turned(click, 48000, 480)
    assert 480 <= heard.argmax() <= 480 + 24
    shape = np.trim_zeros(heard).tolist()
    assert shape == shape[::-1]
    for level, full in ((0.8, 26214), (1.5, 32767), (-1.5, -32768)):
        steady = turned(np.full(1920, level, np.float32), 48000, 1920)
        assert set(steady[480:]) == {full}
    assert heard.dtype == np.int16
