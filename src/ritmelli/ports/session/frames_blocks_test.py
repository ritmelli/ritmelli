from collections.abc import Iterable, Iterator, Sequence
from itertools import count, product, repeat
from random import Random

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.raw_voice.gate import RawBlock
from ritmelli.ports.session.frames import To24k
from ritmelli.ports.session.frames_test import (
    ANY_RATE,
    EVERY_RATE,
    RARE_RATES,
    RATES,
    noise,
    turned,
)


def each_ending_a_frame(rate: int, sizes: Iterable[int]) -> Iterator[int]:
    """Before each block of these sizes, one that leaves the end of a frame to it."""
    done = 0
    ends = ((960 * frame - 1) * rate // 48000 + 1 for frame in count(1))
    for size in sizes:
        end = next(end for end in ends if end >= done + size)
        yield from (end - size - done, size)
        done = end


def filled_by(sizes: Sequence[int], voice: RawBlock) -> NDArray[np.int64]:
    """How many frames the voice has filled at the end of each block of these sizes."""
    taken = np.cumsum(sizes).clip(max=len(voice.pcm))
    return -(-taken * 48000 // voice.rate) // 960


def gate_sizes(rate: int, tens: Sequence[int], up: int) -> list[int]:
    """The sizes of blocks of this many times 10 ms. Where that is no whole number of
    samples, some have one more than others: with `up` at 99, the first one does."""
    return np.diff((np.cumsum((0, *tens)) * rate + up) // 100).tolist()


def same_as_in_seconds(sizes: Sequence[int], rate: int) -> None:
    """The same two seconds over and over give, in blocks of these sizes, the sound they
    have in blocks of a second, and each block gives the frames it fills."""
    two = noise(2 * rate)
    twice = RawBlock(3, 0, rate, np.tile(two, 2))
    seconds = np.concatenate(turned(To24k(), twice, repeat(rate)))
    voice = RawBlock(3, 0, rate, np.resize(two, sum(sizes)))
    out = turned(To24k(), voice, sizes)
    assert all(map(len, out[1::2]))
    pieces = np.concatenate(out)
    whole = np.resize(seconds[100:], pieces.shape)
    whole[:100] = seconds[:100]
    apart = pieces - whole.astype(np.int32)
    assert np.abs(apart).max() <= 1
    assert np.array_equal(np.cumsum([*map(len, out)]), filled_by(sizes, voice))


def larger_blocks(rates: Iterable[int]) -> None:
    draw = Random(5)
    for rate in rates:
        of_a_card = [64 << up for up in range(8) if 64 << up <= rate]
        drawn = [round(rate ** draw.random()) for _ in range(40)]
        split = [*each_ending_a_frame(rate, (*of_a_card, *drawn))]
        same_as_in_seconds(split, rate)
        tens = {rate * n // 100 for n in range(1, 101)}
        tens |= {*range(rate // 100, rate + 1, rate // 100)}
        same_as_in_seconds(sorted(tens), rate)


def each_size_to_20_ms(rates: Iterable[int]) -> None:
    for rate in rates:
        split = [*each_ending_a_frame(rate, range(1, rate // 50 + 1))]
        same_as_in_seconds(split, rate)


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
                filled = filled_by(split[: len(out)], voice)
                assert np.array_equal(np.cumsum([*map(len, out)]), filled)
    for rate in (16000, 44100, 96000):
        voice = RawBlock(3, 0, rate, noise(9600))
        whole = To24k()(voice)
        assert whole.size == 9600 * 24000 // rate // 480 * 480
        assert whole.dtype == np.int16
        for sizes in ((480,), (7, 1, 1300, 2, 441)):
            pieces = np.concatenate(turned(To24k(), voice, sizes * 20))
            assert np.abs(pieces - whole.astype(np.int32)).max() <= 1


def test_each_size_to_20_ms_ends_a_frame_at_a_common_rate() -> None:
    each_size_to_20_ms(EVERY_RATE)


def test_each_size_to_20_ms_ends_a_frame_at_a_rare_rate() -> None:
    each_size_to_20_ms(RARE_RATES)


def test_a_block_to_a_second_gives_its_frames_at_a_common_rate() -> None:
    larger_blocks(EVERY_RATE)


def test_a_block_to_a_second_gives_its_frames_at_a_rare_rate() -> None:
    larger_blocks(RARE_RATES)


def test_the_blocks_the_gate_gives_have_the_sound_of_one_at_any_rate() -> None:
    joined = [[tens] * (36 // tens) for tens in range(1, 9)]
    joined.append([1, 8, 2, 7, 3, 6, 4, 5])
    runs = {
        (rate, tuple(gate_sizes(rate, tens, up)))
        for rate, tens, up in product(ANY_RATE, joined, (0, 99))
    }
    for rate, sizes in runs:
        voice = RawBlock(3, 0, rate, noise(sum(sizes)))
        out = turned(To24k(), voice, sizes)
        apart = np.concatenate(out) - To24k()(voice).astype(np.int32)
        assert np.abs(apart).max() <= 1
        assert np.array_equal(np.cumsum([*map(len, out)]), filled_by(sizes, voice))
