import json
from collections.abc import Callable

import numpy as np
import pytest
from bench import RawVoice
from filter_test import NOW, noise
from filter_test import pytestmark as pytestmark
from numpy.typing import DTypeLike, NDArray

from ritmelli.audio.ring import laid_out

FIRST = 0x9C400001
SECOND = 0x9C400002
OF_ANOTHER_PROCESS = 0x1A2C0001
ABOUT = (3, 5, 48000)
SAMPLES = 32768
LONGEST = SAMPLES // 4
UP_TO_HALF = [(SAMPLES // 2, 2), (SAMPLES // 2 + 1, 1), (SAMPLES + 1, 1), (0, 2)]
UP_TO_THE_LIMIT = [(LONGEST, 2), (LONGEST + 1, 1), (SAMPLES + 1, 1), (0, 2)]
Voice = NDArray[np.float32]


@pytest.fixture
def fresh(pytestconfig: pytest.Config) -> NDArray[np.void]:
    """What a reader finds in a new area, by the layout file alone."""
    file = pytestconfig.rootpath / "filter/abi/raw_voice.layout.json"
    layout = json.loads(file.read_text("utf-8"))

    def struct(name: str, **arrays: DTypeLike) -> np.dtype[np.void]:
        numbers = {f["name"]: f"<u{f['size']}" for f in layout[name]["fields"]}
        return laid_out(layout[name], numbers | arrays)

    blocks = struct("RawVoiceBlock"), 64
    area = np.zeros(1, struct("RawVoiceArea", blocks=blocks, samples=("<f4", SAMPLES)))
    area["magic"], area["version"] = layout["magic"], layout["version"]
    return area


def spoken(seed: int, frames: int, channels: int) -> Voice:
    """A voice in steps of 1/1024, so that no sum of its channels is rounded."""
    steps = np.random.default_rng(seed).integers(-1024, 1025, (frames, channels))
    return (steps / 1024).astype(np.float32)


def uneven(seed: int, frames: int, channels: int) -> Voice:
    """Loud, silent and faint voices, in turns."""
    return noise(seed, frames, channels) * (3.0, 0.0, 1e-9)[seed % 3]


def by_count(_ms: int, written: int) -> Voice:
    return noise(written, 441 + written, 1)


def by_ms(ms: int, _written: int) -> Voice:
    return spoken(1 + ms, 441 + ms, 1)


def take_turns(
    fresh: NDArray[np.void],
    voice_of: Callable[[int, int], Voice],
    *turns: tuple[int, int, int | None, int, int, int],
) -> None:
    """Instances of the filter on one plain memory. A turn is the id of one, the ms of
    its block and those of the second reading of its clock, or None for a call of free.
    Then what the area has: the owner, the ms of the last beat and the blocks. A block
    of one that is no longer the owner is one it began before, and ends only now."""
    area, wanted = fresh.copy(), fresh.copy()
    ids = {turn[0] for turn in turns}
    instances = {each: RawVoice(each, area.ctypes.data) for each in ids}
    start = 0
    for who, ms, later, owner, beat, written in turns:
        voice = voice_of(ms, written)
        ends_late = owner != who and written > wanted["written"]
        if ends_late:
            area["owner"] = who
        if later is None:
            instances[who].free(NOW + ms)
        else:
            instances[who].write(voice, NOW + ms, NOW + later, *ABOUT)
        if ends_late:
            area["owner"], area["owner_beat"] = owner, NOW + beat
        if written > wanted["written"]:
            block = (start, NOW + ms, *ABOUT, len(voice))
            wanted["blocks"][0, written - 1] = block
            wanted["samples"][0, start : start + len(voice)] = voice[:, 0]
            start += len(voice)
        wanted["owner"], wanted["owner_beat"] = owner, NOW + beat
        wanted["written"] = written
        both = area.view(np.uint8), wanted.view(np.uint8)
        np.testing.assert_array_equal(*both, f"at {ms} ms")


def read_back(
    raw: RawVoice,
    area: NDArray[np.uint8],
    fresh: NDArray[np.void],
    edges: list[tuple[int, int]],
    voice_of: Callable[[int, int, int], Voice],
) -> None:
    """Gives `raw` blocks of the usual sizes and of these. `area` is its memory, which
    starts as `fresh`, and after each block all of it is as the header says."""
    count = int(fresh["written"][0])
    start, wide = int(fresh["blocks"]["start"][0, (count - 1) % 64]), count % 2**32
    usual = [(480, 1), (1, 2), (441, 4), (1024, 3)] * 20
    for n, (frames, channels) in enumerate([*usual, *edges, (160, 2), (96, 6)]):
        voice = voice_of(n, frames, channels)
        voice[n % 5 :: 97, n % channels] = (0.5, np.nan, np.inf, -np.inf)[n % 4]
        heard = voice.mean(axis=1)
        heard[~np.isfinite(heard)] = 0
        now = NOW + (10 * n if n % 3 else -n)
        about = (wide + 1 + n, 0xF0000000 + n, wide + 8000 + n)
        raw.write(voice, now, now + 1, *about)
        if 0 < frames <= LONGEST:
            fresh["blocks"][0, count % 64] = (start, now, *about, frames)
            fresh["samples"][0, (start + np.arange(frames)) % SAMPLES] = heard
            start, count = start + frames, count + 1
            fresh["owner"], fresh["owner_beat"] = FIRST, now
            fresh["written"] = count
        np.testing.assert_array_equal(area, fresh.view(np.uint8))


def test_a_reader_gets_each_block_as_written_also_past_the_end_of_the_area(
    fresh: NDArray[np.void],
) -> None:
    for edges, voice_of in (
        (UP_TO_HALF, spoken),
        (UP_TO_THE_LIMIT, noise),
        (UP_TO_THE_LIMIT, uneven),
    ):
        area = fresh.copy()
        raw = RawVoice(FIRST, area.ctypes.data)
        read_back(raw, area.view(np.uint8), fresh.copy(), edges, voice_of)
    count = 0x500070007
    fresh["blocks"]["start"][0, (count - 1) % 64] = 3 * count
    fresh["written"] = count
    area = fresh.copy()
    raw = RawVoice(FIRST, area.ctypes.data)
    read_back(raw, area.view(np.uint8), fresh, UP_TO_THE_LIMIT, uneven)


def test_who_takes_the_place_of_a_stopped_owner_only_beats_for_500_ms_more(
    fresh: NDArray[np.void],
) -> None:
    take_turns(
        np.zeros_like(fresh),
        by_ms,
        (FIRST, 0, 0, FIRST, 0, 1),
        (SECOND, -1, -1, FIRST, 0, 1),
        (SECOND, 1, 1, FIRST, 0, 1),
        (FIRST, 300, 300, FIRST, 300, 2),
        (SECOND, 800, 800, FIRST, 300, 2),
        (SECOND, 801, 801, SECOND, 801, 2),
        (FIRST, 802, 802, SECOND, 801, 2),
        (FIRST, 1302, 1302, FIRST, 1302, 2),
        (FIRST, 5000, 5000, FIRST, 5000, 3),
    )
    take_turns(
        fresh,
        by_count,
        (FIRST, 0, 900, FIRST, 0, 1),
        (SECOND, -1, -1, FIRST, 0, 1),
        (SECOND, 1, 1, FIRST, 0, 1),
        (SECOND, 2, None, FIRST, 0, 1),
        (FIRST, 300, 300, FIRST, 300, 2),
        (SECOND, 800, 800, FIRST, 300, 2),
        (SECOND, 801, 840, SECOND, 801, 2),
        (FIRST, 841, 841, SECOND, 801, 2),
        (SECOND, 1340, 1340, SECOND, 1340, 2),
        (SECOND, 1341, 1341, SECOND, 1341, 3),
        (SECOND, 5000, 5000, SECOND, 5000, 4),
        (FIRST, 5501, 5501, FIRST, 5501, 4),
        (FIRST, 9000, 9000, FIRST, 9000, 5),
        (SECOND, 9501, 9990, SECOND, 9501, 5),
        (FIRST, 10002, 10002, FIRST, 10002, 5),
        (SECOND, 10003, None, FIRST, 10002, 5),
        (FIRST, 12000, 12000, FIRST, 12000, 6),
        (FIRST, 12000, 12000, FIRST, 12000, 7),
        (SECOND, 12500, 20000, FIRST, 12000, 7),
        (SECOND, 12501, 12501, SECOND, 12501, 7),
        (FIRST, 12010, 12010, SECOND, 12501, 8),
        (SECOND, 13001, 20000, SECOND, 13001, 8),
        (SECOND, 15000, 15000, SECOND, 15000, 9),
        (SECOND, 15000, None, 0, 15000, 9),
        (SECOND, 15001, None, 0, 15000, 9),
        (SECOND, 15001, 15001, SECOND, 15001, 10),
        (SECOND, 17000, None, 0, 15001, 10),
    )


def test_a_place_that_its_owner_freed_is_written_at_once_and_a_wait_frees_nothing(
    fresh: NDArray[np.void],
) -> None:
    other = OF_ANOTHER_PROCESS
    take_turns(
        fresh,
        by_count,
        (FIRST, 0, 0, FIRST, 0, 1),
        (other, 1, None, FIRST, 0, 1),
        (FIRST, 2, None, 0, 0, 1),
        (other, 2, 900, other, 2, 2),
        (FIRST, 503, 540, FIRST, 503, 2),
        (FIRST, 1039, None, FIRST, 1039, 2),
        (FIRST, 1040, None, FIRST, 1040, 2),
        (FIRST, 1041, None, 0, 1040, 2),
        (other, 1041, 1041, other, 1041, 3),
        (FIRST, 1542, 3000, FIRST, 1542, 3),
        (other, 2043, 2043, other, 2043, 3),
        (other, 2544, 2544, other, 2544, 4),
        (FIRST, 3000, 3000, other, 2544, 4),
        (FIRST, 3000, None, other, 2544, 4),
        (other, 3001, None, 0, 2544, 4),
        (FIRST, 3001, 3001, FIRST, 3001, 5),
        (FIRST, 3002, None, 0, 3001, 5),
        (other, 3002, 3002, other, 3002, 6),
        (FIRST, 3503, 3510, FIRST, 3503, 6),
        (FIRST, 3511, 3511, FIRST, 3511, 6),
        (FIRST, 3800, None, FIRST, 3800, 6),
        (other, 4012, 4012, FIRST, 3800, 6),
        (FIRST, 4012, None, 0, 3800, 6),
        (other, 4012, 4012, other, 4012, 7),
        (FIRST, 4513, 4550, FIRST, 4513, 7),
        (FIRST, 5051, None, 0, 4513, 7),
    )
