import ctypes
import json
from collections.abc import Iterator
from contextlib import closing
from itertools import pairwise, product
from pathlib import Path
from time import perf_counter, sleep

import numpy as np
import pytest
from bench import Bench, RawVoice, clock, meanwhile
from filter_test import ANOTHER, MICROPHONE, NOW, ONE, Open, noise, raw
from filter_test import layout as layout
from filter_test import name as name
from filter_test import now as now
from filter_test import opened as opened
from filter_test import pytestmark as pytestmark
from filter_test import text as text
from host_test import HALF, TENTH, halving
from numpy.typing import NDArray
from raw_voice_open_test import ANYONE, read_only
from raw_voice_open_test import access as access
from raw_voice_open_test import any_maker as any_maker
from raw_voice_test import FIRST, LONGEST, Voice
from raw_voice_test import fresh as fresh

from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.ring import Ring, target_of
from ritmelli.ports.raw_mic.run import RawMic
from ritmelli.ports.shared_memory.run import open_existing, tick_ms

PICKED, ELSEWHERE = target_of(MICROPHONE), target_of(ANOTHER)
SMALL = np.float32(2**-24)
PAUSES = (0, PICKED), (0xFFFFFFFF, ELSEWHERE), (0xFFFFFFFF, 0)
SOUNDS = (48000, 2, False), (44100, 1, True), (16000, 1, False), (48000, 2, True)
PERMISSIONS = 0, 7, 7, 0, 0xFFFFFFFF, 1, 1, 2, 0
FRAMES = BLOCK, BLOCK, 441, BLOCK, 1, LONGEST, LONGEST + 1, BLOCK, 960
MUTED, SILENT = (2, 3), (7, 8)
Shared = tuple[Ring, tuple[Bench, ...], NDArray[np.void]]


def handles() -> int:
    kernel, count = ctypes.WinDLL("kernel32"), ctypes.c_uint32()
    kernel.GetProcessHandleCount(ctypes.c_void_p(-1), ctypes.byref(count))
    return count.value


def play(
    ring: Ring, bench: Bench, now: list[int], rate: int, channels: int, allowed: bool
) -> Iterator[tuple[int, Voice, object]]:
    """Blocks of each kind, with an effect, a mute and music. Gives for each one the
    permission, the voice that went in, and what the game and the ring got."""
    ring.preset(halving(rate))
    for n, (number, frames) in enumerate(zip(PERMISSIONS, FRAMES, strict=True)):
        now[0] = NOW + 10 * n
        clock(now[0])
        permission = number if allowed else 0
        ring.session_voice(permission)
        ring.heartbeat(n in MUTED)
        ring.write(noise(n, BLOCK, 2) * TENTH)
        voice = noise(50 + n, frames, channels) * HALF
        heard = bench.block(voice, n in SILENT)
        yield permission, voice * (n not in SILENT), (heard, raw(ring))


def says(area: NDArray[np.void], at: int, *order: Bench) -> list[tuple[int, int]]:
    """The permission and the microphone of what the area gets from a block of each
    copy, in turns. (0, 0) when it gets nothing."""
    clock(at)
    got = list[tuple[int, int]]()
    for each in order:
        count = int(area["written"][0])
        each.block(ONE)
        block = area["blocks"][0, count % 64][["permission", "microphone"]]
        got.append(block.item() if area["written"] > count else (0, 0))
    return got


@pytest.fixture
def shared(
    opened: Open, access: str, any_maker: None, fresh: NDArray[np.void]
) -> Iterator[Shared]:
    """Two copies on the picked microphone and one on another, with one area for all, as
    the system makes it."""
    microphones = MICROPHONE, MICROPHONE, ANOTHER
    ring, *copies = opened(*microphones, access=f"O:SY{access}{ANYONE}")
    with closing(read_only(copies[0].area, fresh.nbytes)) as read:
        yield ring, tuple(copies), read.memory.view(fresh.dtype)


def test_1000_openings_of_a_microphone_change_no_sample_and_keep_no_handle(
    opened: Open, access: str
) -> None:
    ring, bench = opened(MICROPHONE, access=access)
    ring.target(PICKED)
    before = handles()
    for _ in range(1000):
        bench.unlock()
        with pytest.raises(FileNotFoundError):
            read_only(bench.area, 1)
        bench.lock()
        read_only(bench.area, 1).close()
        assert bench.block(ONE) == (ONE.tolist(), False)
    assert 0 < before and handles() < before + 10
    left_open = Bench(f"{bench.ring}Left", MICROPHONE, access=access)
    read_only(left_open.area, 1).close()
    left_open.drop()
    left_open.close()
    assert open_existing(left_open.ring, 1) is None
    with pytest.raises(FileNotFoundError):
        read_only(left_open.area, 1)


def test_the_area_has_the_raw_voice_of_each_block_under_a_permission_and_no_other(
    opened: Open, access: str, fresh: NDArray[np.void], now: list[int]
) -> None:
    ring, _ = opened(None)
    ring.target(PICKED)
    for rate, channels, voice_only in SOUNDS:
        heard = list[list[object]]()
        for allowed in (False, True):
            _, bench = opened(MICROPHONE, rate=rate, channels=channels, access=access)
            bench.voice_only(voice_only)
            wanted, start = fresh.copy(), 0
            heard.append([])
            with closing(bench), closing(read_only(bench.area, fresh.nbytes)) as read:
                blocks = play(ring, bench, now, rate, channels, allowed)
                for permission, voice, gave in blocks:
                    heard[-1].append(gave)
                    if permission and len(voice) <= LONGEST:
                        about = now[0], permission, PICKED, rate, len(voice)
                        wanted["blocks"][0, wanted["written"]] = (start, *about)
                        end = start + len(voice)
                        wanted["samples"][0, start:end] = voice.mean(axis=1)
                        start, wanted["owner_beat"] = end, now[0]
                        wanted["written"] += 1
                    area = read.memory.view(fresh.dtype).copy()
                    wanted["owner"] = area["owner"]
                    assert bool(area["owner"]) == bool(permission)
                    np.testing.assert_array_equal(area, wanted)
        assert heard[0] == heard[1]


def test_a_copy_with_no_area_of_its_own_sounds_the_same_and_writes_in_no_other(
    opened: Open, access: str, fresh: NDArray[np.void], now: list[int]
) -> None:
    ring, _ = opened(None)
    ring.target(PICKED)

    def opens(microphone: str | None, rule: str) -> tuple[Bench, list[object]]:
        _, bench = opened(microphone, channels=2, access=rule)
        return bench, [gave for *_, gave in play(ring, bench, now, RATE, 2, True)]

    bench, wanted = opens(MICROPHONE, access)
    bench.close()
    for microphone, rule in ((None, access), (MICROPHONE, "no access")):
        bench, heard = opens(microphone, rule)
        assert heard == wanted
        with pytest.raises(FileNotFoundError):
            read_only(bench.area, 1)
        bench.close()
    squatter = RawVoice(FIRST)
    squatter.open(bench.area, access + ANYONE)
    bench, heard = opens(MICROPHONE, access + ANYONE)
    assert heard == wanted
    with closing(read_only(bench.area, fresh.nbytes)) as read:
        np.testing.assert_array_equal(read.memory.copy(), fresh.view(np.uint8))
    squatter.close(NOW)
    _, host = opened(MICROPHONE, host=True, access=access)
    ring.session_voice(3)
    host.block(ONE)
    bench.block(noise(1, BLOCK, 2))
    with pytest.raises(FileNotFoundError):
        read_only(bench.area, 1)


def test_after_a_pause_the_first_copy_to_come_gives_the_voice_in_its_first_block(
    shared: Shared,
) -> None:
    ring, (first, second, other), area = shared
    at, orders = NOW, ((first, second), (second, first))
    for n, (pause, *pair) in enumerate(product(PAUSES, orders, orders), 1):
        for order in pair:
            ring.target(PICKED)
            ring.session_voice(n)
            assert says(area, at, *order) == [(n, PICKED), (0, 0)]
            ring.session_voice(pause[0])
            ring.target(pause[1])
            for _ in range(100):
                at += 10
                assert says(area, at, first, second) == [(0, 0)] * 2
    ring.target(PICKED)
    first.block(ONE)
    ring.target(ELSEWHERE)
    assert says(area, at, other, first, second) == [(0, 0)] * 3
    assert says(area, at, other) == [(0xFFFFFFFF, ELSEWHERE)]


def test_a_copy_in_its_wait_beats_and_frees_the_area_once_the_wait_is_over(
    shared: Shared,
) -> None:
    ring, (first, second, _), area = shared
    nothing, at = [(0, 0)] * 2, NOW
    for n, pause in enumerate(PAUSES, 1):
        ring.target(PICKED)
        ring.session_voice(n)
        assert says(area, at, first) == [(n, PICKED)]
        clock(at + 501)
        meanwhile(lambda: second.block(ONE), lambda late=at + 800: clock(late))
        assert area["owner_beat"] == at + 501
        second.unlock()
        assert area["owner_beat"] == at + 800
        second.lock()
        assert says(area, at + 800, first, second) == nothing
        assert says(area, at + 1300, second, first) == nothing
        assert says(area, at + 1301, second, first) == [(n, PICKED), (0, 0)]
        at += 1802
        assert says(area, at, first) == [(0, 0)]
        ring.session_voice(pause[0])
        ring.target(pause[1])
        for _ in range(11):
            at += 100
            assert says(area, at, second, first) == nothing
        ring.target(PICKED)
        ring.session_voice(n + 10)
        assert says(area, at, second, first) == [(n + 10, PICKED), (0, 0)]
        ring.target(0)
        assert says(area, at, first, second) == nothing
        ring.target(PICKED)
        ring.session_voice(n + 20)
        meanwhile(lambda: first.block(ONE), lambda: ring.session_voice(0))
        assert area["blocks"]["permission"].max() == n + 20
        assert says(area, at, first, second) == nothing


def test_a_session_hears_the_picked_microphone_with_a_copy_that_knows_none_open_first(
    opened: Open, access: str, any_maker: None, now: list[int], tmp_path: Path
) -> None:
    clock(-1)
    ring, unaware = opened(None, access=f"O:SY{access}")
    _, picked = opened(MICROPHONE, access=f"O:SY{access}")
    for name, used in (("ring", picked.ring), ("raw_voice", picked.area)):
        file = Path(__file__).parents[1] / "abi" / f"{name}.layout.json"
        layout = json.loads(file.read_text("utf-8")) | {"map": used}
        (tmp_path / file.name).write_text(json.dumps(layout), "utf-8")
    ring.target(PICKED)
    with closing(RawMic.open(tmp_path, lambda _target: lambda: False)) as mic:
        mic.allow(True)
        heard, spoken, began = [*mic.take()], 0, perf_counter()
        while len(heard) < 20 and (late := perf_counter() - began) < 6:
            now[0] = tick_ms()
            ring.heartbeat(False)
            ring.session_voice(7 + int(late / 2))
            unaware.block(-ONE)
            voice = np.arange(spoken, spoken + BLOCK, dtype=np.float32)
            picked.block(voice * SMALL)
            spoken += BLOCK
            assert raw(ring) == (-ONE).tolist()
            sleep(0.01)
            heard += mic.take()
    assert len(heard) >= 20
    for each in heard:
        assert np.unique(np.diff(each.pcm)).tolist() == [SMALL]
    assert all(a.pcm[-1] < b.pcm[0] for a, b in pairwise(heard))
