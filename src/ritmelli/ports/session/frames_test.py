from collections.abc import Iterable
from itertools import product, repeat
from random import Random

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.raw_voice.gate import RawBlock
from ritmelli.ports.session.frames import TAPS, To24k

RATES = (8000, 16000, 44100, 48000, 96000)


def tone(hz: float, rate: int) -> NDArray[np.float32]:
    """One second."""
    wave = np.sin(2 * np.pi * hz * np.arange(rate) / rate) / 2
    return wave.astype(np.float32)


def noise(size: int) -> NDArray[np.float32]:
    return np.random.default_rng(5).uniform(-0.9, 0.9, size).astype(np.float32)


def turned(
    to24k: To24k, voice: RawBlock, sizes: Iterable[int]
) -> list[NDArray[np.int16]]:
    """What comes out for each block, with the voice in blocks of these sizes."""
    out: list[NDArray[np.int16]] = []
    done = 0
    for size in sizes:
        pcm = voice.pcm[done : done + size]
        out.append(to24k(voice._replace(start=voice.start + done, pcm=pcm)))
        done += size
        if done >= len(voice.pcm):
            break
    return out


def heard(voice: NDArray[np.float32], rate: int) -> NDArray[np.int16]:
    """The voice in blocks of 10 ms."""
    out = turned(To24k(), RawBlock(3, 0, rate, voice), repeat(rate // 100))
    return np.concatenate(out).ravel()


def lost(hz: float) -> float:
    """In dB. The first frame has the start of the tone, which is a click."""
    sent = tone(hz, 48000)
    left = heard(sent, 48000)[480:] / 32768
    return 10 * float(np.log10(np.mean(np.square(sent)) / np.mean(np.square(left))))


def test_a_tone_keeps_its_pitch_and_its_length_from_any_microphone() -> None:
    for rate in RATES:
        voice = heard(tone(1000, rate), rate)
        assert len(voice) == 24000
        assert np.abs(np.fft.rfft(voice)).argmax() == 1000


def test_what_24_khz_cannot_hold_does_not_fold_back_into_the_voice() -> None:
    for hz in (200, 1000, 4000, 9500):
        assert abs(lost(hz)) < 0.5
    assert lost(10000) < 2.5
    for hz in (12100, 12500, 15000, 23000):
        assert lost(hz) > 50


def test_blocks_of_any_size_give_the_sound_of_one_also_around_a_cut() -> None:
    draw = Random(5)
    for rate in RATES:
        to24k, second, cut = To24k(), noise(rate), draw.randrange(rate)
        for generation, pcm in enumerate((second[:cut], second[cut:], second)):
            voice = RawBlock(generation, 0, rate, pcm)
            whole = To24k()(voice).astype(np.int32)
            assert whole.shape == (len(pcm) * 50 // rate, 480)
            sizes = draw.choices((0, 1, 2, 7, rate // 100, rate * 8 // 100), k=300)
            pieces = np.concatenate(turned(to24k, voice, sizes))
            assert np.abs(pieces - whole).max() <= 1


def test_after_a_cut_the_voice_is_the_one_of_a_new_start() -> None:
    old, new, none = np.split(noise(2234), (1234, 2234))
    cuts = ((4, 0), (4, 1234), (3, 1235), (3, 0))
    for rate, (generation, start) in product((8000, 44100, 48000), cuts):
        after = RawBlock(generation, start, rate, new)
        for empty in ((), (after._replace(pcm=none),)):
            to24k = To24k()
            before = RawBlock(3, 0, rate, old)
            assert not to24k.follows(before)
            to24k(before)
            assert to24k.follows(before._replace(start=1234))
            assert not to24k.follows(after)
            for block in empty:
                assert to24k(block).shape == (0, 480)
                assert to24k.follows(after)
            assert np.array_equal(to24k(after), To24k()(after))


def test_a_click_keeps_its_shape_and_a_loud_voice_stops_at_full_scale() -> None:
    click = np.zeros(1920, np.float32)
    click[960] = 1
    voice = heard(click, 48000)
    first, *_, last = np.flatnonzero(voice)
    assert (first, last) == (480, 480 + TAPS // 2)
    shape = voice[first : last + 1].tolist()
    assert shape == shape[::-1]
    for level, full in ((0.7, 22938), (0.8, 26214), (1.5, 32767), (-1.5, -32768)):
        steady = heard(np.full(1920, level, np.float32), 48000)
        assert set(steady[480:]) == {full}
    assert voice.dtype == np.int16
