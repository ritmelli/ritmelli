from collections.abc import Iterable, Iterator
from itertools import product, repeat
from random import Random

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.core.voice import To48k
from ritmelli.audio.raw_voice.gate import RawBlock
from ritmelli.audio.waveform_test import tone
from ritmelli.ports.session.frames import To24k

RATES = (8000, 16000, 44100, 48000, 96000)
EVERY_RATE = [base << up for base in (8000, 11025, 12000) for up in range(5)]
RARE_RATES = (12300, 48048, *Random(5).sample(range(8000, 192001), 3))
ANY_RATE = (*EVERY_RATE, *RARE_RATES)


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


def each_ending_a_frame(rate: int, sizes: Iterable[int]) -> Iterator[int]:
    """Before each block of these sizes, one that leaves the end of a frame to it."""
    done = 0
    for frame, size in enumerate(sizes, 1):
        end = (960 * frame - 1) * rate // 48000 + 1
        yield from (end - size - done, size)
        done = end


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


def test_blocks_of_any_size_give_the_sound_of_one_also_around_a_cut() -> None:
    draw = Random(5)
    for rate in RATES:
        to24k, second, cut = To24k(), noise(rate), draw.randrange(rate)
        for generation, pcm in enumerate((second[:cut], second[cut:], second)):
            voice = RawBlock(generation, 0, rate, pcm)
            whole = To24k()(voice)
            assert whole.dtype == np.int16
            assert whole.shape == (len(pcm) * 50 // rate, 480)
            sizes = draw.choices((0, 1, 2, 7, rate // 100, rate * 8 // 100), k=300)
            sizes[9:9] = [1] * 1000
            others = [2] * 1000 + [rate // 50, rate * 3 // 100, rate // 25] * 12
            for each, split in ((to24k, sizes), (To24k(), others)):
                out = turned(each, voice, split)
                pieces = np.concatenate(out)
                assert np.abs(pieces - whole.astype(np.int32)).max() <= 1
                taken = np.cumsum(split[: len(out)]).clip(max=len(pcm))
                filled = -(-taken * 48000 // rate) // 960
                assert np.array_equal(np.cumsum([*map(len, out)]), filled)
    for rate in (16000, 44100, 96000):
        voice = RawBlock(3, 0, rate, noise(9600))
        whole = To24k()(voice)
        assert whole.size == 9600 * 24000 // rate // 480 * 480
        assert whole.dtype == np.int16
        for sizes in ((480,), (7, 1, 1300, 2, 441)):
            pieces = np.concatenate(turned(To24k(), voice, sizes * 20))
            assert np.abs(pieces - whole.astype(np.int32)).max() <= 1
    for rate in (*RATES, *RARE_RATES):
        short = [*each_ending_a_frame(rate, range(1, rate // 50 + 1))]
        voice = RawBlock(3, 0, rate, noise(sum(short)))
        whole = np.concatenate(turned(To24k(), voice, repeat(rate)))
        for split in (short, range(rate // 100, rate + 1, rate // 100)):
            out = turned(To24k(), voice, split)
            assert all(map(len, out[1::2]))
            pieces = np.concatenate(out)
            apart = pieces - whole[: len(pieces)].astype(np.int32)
            assert np.abs(apart).max() <= 1


def test_a_long_voice_with_no_cut_stays_right_to_its_end() -> None:
    for rate in EVERY_RATE:
        voice = RawBlock(3, 0, rate, np.tile(noise(rate), 62))
        out = np.concatenate(turned(To24k(), voice, repeat(rate // 25)))
        seconds = out.reshape(62, 24000)
        assert np.array_equal(seconds[1, 480:], seconds[0, 480:])
        assert np.array_equal(seconds[2:], seconds[1:-1])
        a_day_in = RawBlock(900, 86400 * rate, rate, noise(rate))
        out = np.concatenate(turned(To24k(), a_day_in, repeat(rate // 25)))
        assert np.array_equal(out.ravel(), seconds[0])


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
    for level, full in (
        (0.00002, 1),
        (0.0005, 16),
        (0.7, 22938),
        (0.8, 26214),
        (1.5, 32767),
        (-1.5, -32768),
    ):
        steady = heard(np.full(1920, level, np.float32), 48000)
        assert set(steady[480:]) == {full}
    click = np.zeros(1920, np.float32)
    click[960] = 1
    voice = heard(click, 48000)
    first, *_, last = np.flatnonzero(voice)
    assert (first, last) == (480, 510)
    shape = voice[first : last + 1].tolist()
    assert shape == shape[::-1]
    louder = heard(2 * click, 48000)
    assert np.abs(louder - 2 * voice.astype(np.int32)).max() <= 1
