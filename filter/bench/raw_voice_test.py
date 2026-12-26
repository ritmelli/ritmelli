import json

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


def take_turns(
    fresh: NDArray[np.void], *turns: tuple[int, int, int | None, int, int, int]
) -> None:
    """Instances of the filter on one plain memory. A turn is the id of one, the ms of
    its block and those of the second reading of its clock, or None for a call of free.
    Then what the area has: the owner, the ms of the last beat and the blocks."""
    area, wanted = fresh.copy(), fresh.copy()
    ids = {turn[0] for turn in turns}
    instances = {each: RawVoice(each, area.ctypes.data) for each in ids}
    start = 0
    for who, ms, later, owner, beat, written in turns:
        voice = noise(written, 441 + written, 1)
        if later is None:
            instances[who].free(NOW + ms)
        else:
            instances[who].write(voice, NOW + ms, NOW + later, *ABOUT)
        if written > wanted["written"]:
            block = (start, NOW + ms, *ABOUT, len(voice))
            wanted["blocks"][0, written - 1] = block
            wanted["samples"][0, start : start + len(voice)] = voice[:, 0]
            start += len(voice)
        wanted["owner"], wanted["owner_beat"] = owner, NOW + beat
        wanted["written"] = written
        both = area.view(np.uint8), wanted.view(np.uint8)
        np.testing.assert_array_equal(*both, f"at {ms} ms")


def read_back(new: NDArray[np.void], before: int, *gains: float) -> None:
    """Blocks with these gains, in turns, on an area that had that many before."""
    fresh = new.copy()
    start, count, wide = 3 * before, before, before % 2**32
    fresh["blocks"]["start"][0, (count - 1) % 64] = start
    fresh["written"] = count
    area = fresh.copy()
    raw = RawVoice(FIRST, area.ctypes.data)
    usual = [(480, 1), (1, 2), (441, 4), (1024, 3)] * 20
    edges = [(LONGEST, 2), (LONGEST + 1, 1), (SAMPLES + 1, 1), (0, 2), (160, 2)]
    for n, (frames, channels) in enumerate(usual + edges):
        voice = noise(n, frames, channels) * gains[n % len(gains)]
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
        np.testing.assert_array_equal(area.view(np.uint8), fresh.view(np.uint8))


def test_a_reader_gets_each_block_as_written_also_past_the_end_of_the_area(
    fresh: NDArray[np.void],
) -> None:
    read_back(fresh, 0, 1.0)
    read_back(fresh, 0x500070007, 3.0, 0.0, 1e-9)


def test_who_takes_the_place_of_a_stopped_owner_only_beats_for_500_ms_more(
    fresh: NDArray[np.void],
) -> None:
    take_turns(
        fresh,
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
    )


def test_a_place_that_its_owner_freed_is_written_at_once_and_a_wait_frees_nothing(
    fresh: NDArray[np.void],
) -> None:
    other = OF_ANOTHER_PROCESS
    take_turns(
        fresh,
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
