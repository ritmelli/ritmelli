from collections.abc import Iterable
from itertools import chain, cycle, product, repeat
from random import Random

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.core.voice import To48k
from ritmelli.audio.raw_voice.gate import RawBlock
from ritmelli.audio.waveform_test import tone
from ritmelli.ports.session.frames import To24k

RATES = (8000, 16000, 44100, 48000, 96000)
EVERY_RATE = [base << up for base in (8000, 11025, 12000) for up in range(5)]
DRAWN_RATES = [
    rate for top in (192001, 48001) for rate in Random(5).sample(range(8000, top), 3)
]
RARE_RATES = (12300, 37800, 40000, 48048, 50000, *DRAWN_RATES)
HIGH_RATES = (352800, 384000)
ANY_RATE = (*EVERY_RATE, *RARE_RATES, *HIGH_RATES)
HOUR = 3600
STARTS = (62, 600, HOUR, 5 * HOUR, 24 * HOUR, 25 * HOUR, 2400 * HOUR)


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
        assert out[-1].dtype == np.int16
        done += size
        if done >= len(voice.pcm):
            break
    return out


def heard(voice: NDArray[np.float32], rate: int) -> NDArray[np.int16]:
    """The voice in blocks of 10 ms."""
    out = turned(To24k(), RawBlock(3, 0, rate, voice), repeat(rate // 100))
    return np.concatenate(out).ravel()


def lost(hz: float, rate: int) -> float:
    """In dB. The first frame has the start of the tone, which is a click."""
    sent = tone(hz, 0.5, 1, rate)
    left = heard(sent, rate)[480:] / 32768
    return 10 * float(np.log10(np.mean(np.square(sent)) / np.mean(np.square(left))))


def by_way_of_48k(voice: NDArray[np.float32], rate: int) -> NDArray[np.int16]:
    """The voice as a microphone at 48 kHz would send it. `To48k` gives that one back a
    sample late."""
    return heard(np.roll(To48k(48000)((voice,), rate), -1), 48000)


def test_a_tone_keeps_its_pitch_length_and_loudness_from_any_microphone() -> None:
    for rate in RATES:
        voice = heard(tone(1000, 0.5, 2, rate), rate)
        assert len(voice) == 48000
        assert np.abs(np.fft.rfft(voice)).argmax() == 2000
        assert abs(lost(1000, rate)) < 0.5
    level_and_hiss = np.tile(np.array((0.254, 0.246), np.float32), 300 * 48000)
    sizes = chain(repeat(480, 121 * 100), repeat(3840))
    out = np.concatenate(turned(To24k(), RawBlock(3, 0, 48000, level_and_hiss), sizes))
    assert out.shape == (600 * 50, 480)
    assert np.all(out[1:] == 8192)
    repeated = RawBlock(3, 0, 48000, np.tile(noise(48000), 130))
    blocks = turned(To24k(), repeated, repeat(960))
    assert all(len(block) == 1 for block in blocks)
    seconds = np.concatenate(blocks).reshape(130, 24000)
    assert np.all(seconds[2:] == seconds[1])


def test_what_24_khz_cannot_hold_does_not_fold_back_into_the_voice() -> None:
    for hz in (200, 4000, 9500):
        assert abs(lost(hz, 48000)) < 0.5
    assert abs(lost(10500, 48000) - 6.02) < 0.005
    assert abs(lost(11500, 48000) - 29.7) < 0.1
    assert lost(10000, 48000) < 2.5
    assert abs(lost(9000, 48000) - lost(1000, 48000)) < 1
    for hz in (12100, 12500, 15000, 23000):
        assert lost(hz, 48000) > 50
    for rate in (44100, 96000):
        assert lost(15000, rate) > 30
    for rate in ANY_RATE:
        sent = noise(rate // 10)
        apart = heard(sent, rate) - by_way_of_48k(sent, rate).astype(np.int32)
        assert np.abs(apart[480:]).max() <= 1
        sent[0] = 0
        late = heard(np.concatenate((np.zeros(rate, np.float32), sent)), rate)[24000:]
        assert np.abs(late - heard(sent, rate).astype(np.int32)).max() <= 1


def test_a_long_voice_with_no_cut_stays_right_to_its_end() -> None:
    for rate in EVERY_RATE:
        voice = RawBlock(3, 0, rate, np.tile(noise(rate), 62))
        out = np.concatenate(turned(To24k(), voice, repeat(rate // 25)))
        seconds = out.reshape(62, 24000)
        assert np.array_equal(seconds[1, 480:], seconds[0, 480:])
        assert np.array_equal(seconds[2:], seconds[1:-1])
    for rate in ANY_RATE:
        voice = RawBlock(3, 0, rate, noise(rate))
        from_0 = np.concatenate(turned(To24k(), voice, repeat(rate // 25)))
        for start in STARTS:
            late = voice._replace(generation=900, start=start * rate)
            out = np.concatenate(turned(To24k(), late, repeat(rate // 25)))
            assert np.array_equal(out, from_0)


def test_one_voice_after_another_comes_out_the_same_at_any_hour() -> None:
    mixed = (1, 1, 2, 1, 3, 2, 2, 3, 3)
    for rate, tens in product(ANY_RATE, ((1,), (2,), (3,), (4,), mixed)):
        sizes = [rate * n // 100 for n in tens]
        voice = RawBlock(3, 0, rate, noise(rate // 4))
        to24k, whole = To24k(), To24k()(voice)
        from_0 = np.concatenate(turned(to24k, voice, cycle(sizes)))
        assert np.abs(from_0 - whole.astype(np.int32)).max() <= 1
        for generation, start in enumerate((*STARTS, 0), 10**6):
            late = voice._replace(generation=generation, start=start * rate)
            out = np.concatenate(turned(to24k, late, cycle(sizes)))
            assert np.array_equal(out, from_0)


def test_after_a_cut_the_voice_is_the_one_of_a_new_start() -> None:
    others = [RawBlock(3, 0, rate, noise(rate // 36)) for rate in ANY_RATE]
    for rate in ANY_RATE:
        old, new = np.split(noise(rate // 20), (rate // 36,))
        before, after = RawBlock(3, 0, rate, old), RawBlock(4, 0, rate, new)
        late = after._replace(start=len(old))
        gap = late._replace(generation=3, start=len(old) + 1)
        skipped = after._replace(generation=5)
        back, far = gap._replace(start=len(old) - 1), gap._replace(start=2 * rate)
        cuts = (late, gap, gap._replace(start=0), skipped, back, far)
        pairs = (*product((before,), cuts), *product(others, (after,)))
        for first, cut in pairs:
            for empty in ((), (cut._replace(pcm=new[:0]),)):
                to24k = To24k()
                for block in (first, *empty):
                    to24k(block)
                assert np.array_equal(to24k(cut), To24k()(cut))
            to24k = To24k()
            to24k(first)
            assert to24k(cut._replace(pcm=new[:0])).shape == (0, 480)
    from_480, from_0, voice = To24k(), To24k(), noise(1920)
    for start in range(0, 1920, 480):
        block = RawBlock(3, start, 48000, voice[start : start + 480])
        late = from_480(block._replace(start=start + 480))
        assert np.array_equal(late, from_0(block))
    first = RawBlock(3, 480, 48000, noise(480))
    for cut in (first._replace(start=961), first._replace(generation=4, start=960)):
        to24k = To24k()
        to24k(first)
        assert np.array_equal(to24k(cut), To24k()(cut))


def test_a_click_keeps_its_shape_and_a_loud_voice_stops_at_full_scale() -> None:
    levels = (
        (0.00002, 1),
        (0.0005, 16),
        (0.7, 22938),
        (0.8, 26214),
        (1.5, 32767),
        (-1.5, -32768),
    )
    for level, full in levels:
        steady = heard(np.full(1920, level, np.float32), 48000)
        assert set(steady[480:]) == {full}
    for rate, tens, (level, full) in product(ANY_RATE, (1, 2, 3, 4), levels):
        voice = RawBlock(3, 0, rate, np.full(rate // 10, level, np.float32))
        steady = np.concatenate(turned(To24k(), voice, repeat(rate * tens // 100)))
        assert set(steady[1:].ravel()) == {full}
    click = np.zeros(1920, np.float32)
    click[960] = 1
    voice = heard(click, 48000)
    first, *_, last = np.flatnonzero(voice)
    assert (first, last) == (480, 510)
    shape = voice[first : last + 1].tolist()
    assert shape == shape[::-1]
    louder = heard(2 * click, 48000)
    assert np.abs(louder - 2 * voice.astype(np.int32)).max() <= 1
