import json
import struct
from collections.abc import Callable
from functools import partial

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.raw_voice import area
from ritmelli.audio.raw_voice.area import Area, AreaLayout
from ritmelli.audio.ring import Layout, RawLook, Ring

BLOCKS = 64
SAMPLES = 32768
LONGEST = 8192
MIC = 2568488211
OTHER = 25684882
BOOT = 5_000_000_000


class Bench:
    """The app on a ring and the filter on an area that the reader cannot write. Each
    sample is its own frame number, and the last block before the reader opens leaves
    5 slots to the end of the blocks and 31990 frames to the end of the samples."""

    def __init__(self, ring_text: str, area_text: str) -> None:
        self.now = BOOT
        layout = Layout.parse(ring_text)
        memory = np.zeros(layout.size, np.uint8)
        self.app = memory.view(layout.ring)
        self.app["magia"], self.app["versao"] = layout.magic, layout.version
        self.ring = Ring(memory, layout, lambda: self.now)
        self.ring.target(MIC)
        self.ring.session_voice(7)
        self.layout = AreaLayout.parse(area_text)
        self.memory = np.zeros(self.layout.size, np.uint8)
        fields = json.loads(area_text)["RawVoiceArea"]["fields"]
        self.offsets = {field["name"]: field["offset"] for field in fields}
        self.put("magic", "<II", self.layout.magic, self.layout.version)
        self.frame, self.count = 3 * SAMPLES + 298, 3 * BLOCKS - 6
        self.write(480)
        self.area = self.opened()
        self.meanwhile: list[Callable[[], None]] = []

    def opened(self) -> Area:
        seen = self.memory.view()
        seen.flags.writeable = False
        return Area(seen, self.layout, self.ring, lambda: self.now)

    def put(self, field: str, form: str, *values: int, at: int = 0) -> None:
        struct.pack_into(form, self.memory, self.offsets[field] + at, *values)

    def write(
        self, frames: int, permission: int = 7, mic: int = MIC, rate: int = 48000
    ) -> None:
        said = np.arange(self.frame, self.frame + frames)
        samples = self.memory[self.offsets["samples"] :][: 4 * SAMPLES].view("<f4")
        samples[said % SAMPLES] = said
        slot = 32 * (self.count % BLOCKS)
        block = self.frame, self.now, permission, mic, rate, frames
        self.put("blocks", "<qqIIII", *block, at=slot)
        self.frame, self.count = self.frame + frames, self.count + 1
        self.put("owner", "<I", 3)
        self.put("owner_beat", "<q", self.now)
        self.put("written", "<q", self.count)

    def look(self) -> tuple[bool, int, list[float]]:
        look = self.area.raw_voice()
        return look.whole, look.rate, look.pcm.tolist()


@pytest.fixture
def texts(pytestconfig: pytest.Config) -> tuple[str, str]:
    abi = pytestconfig.rootpath / "filter/abi"
    of_ring, of_area = abi / "ring.layout.json", abi / "raw_voice.layout.json"
    return of_ring.read_text("utf-8"), of_area.read_text("utf-8")


@pytest.fixture
def bench(texts: tuple[str, str], monkeypatch: pytest.MonkeyPatch) -> Bench:
    made, between = Bench(*texts), area.between

    def copied(
        samples: NDArray[np.float32], start: int, end: int
    ) -> tuple[NDArray[np.float32], ...]:
        views = between(samples, start, end)
        while made.meanwhile:
            made.meanwhile.pop(0)()
        return views

    monkeypatch.setattr(area, "between", copied)
    return made


def test_an_area_of_another_form_magic_or_version_is_refused(
    texts: tuple[str, str], bench: Bench
) -> None:
    for old, new, said in (
        ('"rate", "offset": 24, "size": 4', '"rate", "offset": 24, "size": 8', "rate"),
        ('"size": 131072', '"size": 131068', "samples"),
        ('"written", "offset": 133144', '"written", "offset": 133148', "written"),
    ):
        assert old in texts[1]
        with pytest.raises(ValueError, match=f"^{said}: "):
            AreaLayout.parse(texts[1].replace(old, new))
    magic, version = bench.layout.magic, bench.layout.version
    for found in ((magic, version + 1), (0, version)):
        bench.put("magic", "<II", *found)
        said = f"magic {found[0]:#x} and version {found[1]}, the layout {magic:#x} and"
        with pytest.raises(ValueError, match=said):
            bench.opened()


def test_the_blocks_since_the_look_before_come_out_in_order_past_both_ends(
    bench: Bench,
) -> None:
    assert bench.look() == (True, 0, [])
    for sizes in (
        [480],
        [441, 1, 1024],
        [],
        [160] * 9,
        [LONGEST],
        [7000, 8000],
        [8191, 3000],
    ):
        first = bench.frame
        for frames in sizes:
            bench.write(frames)
        assert bench.look() == (True, 48000, list(range(first, bench.frame)))


def test_a_block_of_another_permission_or_microphone_stays_out(bench: Bench) -> None:
    good: list[int] = []
    for permission, mic in ((6, MIC), (8, MIC), (7, OTHER), (7, 0)):
        good += range(bench.frame, bench.frame + 480)
        bench.write(480, rate=44100)
        bench.write(441, permission, mic, rate=16000)
    assert bench.look() == (True, 44100, good)
    bench.write(30, 6, rate=16000)
    assert bench.look() == (True, 44100, [])
    bench.ring.session_voice(3_000_000_000)
    bench.ring.target(OTHER)
    first = bench.frame
    bench.write(480, rate=44100)
    bench.write(512, 3_000_000_000, OTHER, rate=16000)
    assert bench.look() == (True, 16000, list(range(first + 480, first + 992)))


def test_what_the_app_says_comes_from_the_ring_and_the_rest_from_the_area(
    bench: Bench,
) -> None:
    def said(look: RawLook) -> tuple[object, ...]:
        return look[:6]

    bench.app["voz_dono"], bench.app["voz_batida"] = 9, BOOT - 900
    bench.app["leitor"][0]["dono"][0] = 5
    bench.app["leitor"][0]["batida"][0] = BOOT
    assert bench.ring.raw_voice().stranger
    bench.ring.heartbeat(False)
    bench.now += 40
    bench.write(480)
    bench.now += 13
    assert said(bench.area.raw_voice()) == (7, MIC, 53, 13, (3,), False)
    bench.ring.session_voice(0)
    bench.ring.target(OTHER)
    bench.ring.heartbeat(True)
    bench.put("owner", "<I", 0)
    bench.now += 2
    assert said(bench.area.raw_voice()) == (0, OTHER, 2, 15, (0,), False)
    bench.ring.session_voice(7)
    bench.ring.target(MIC)
    bench.write(480)
    bench.now += 30
    bench.meanwhile = [
        partial(bench.put, "owner", "<I", 4_000_000_000),
        partial(bench.put, "owner_beat", "<q", bench.now),
    ]
    waiting = bench.area.raw_voice()
    assert (waiting.source, waiting.voice_ms) == ((4_000_000_000,), 30)
    bench.memory[bench.offsets["owner"] :] = 0
    unwritten = bench.opened().raw_voice()
    assert (unwritten.whole, unwritten.voice_ms) == (True, bench.now)


def test_a_look_is_whole_until_the_filter_may_have_come_round_to_it(
    bench: Bench,
) -> None:
    told: list[bool] = []
    for before, meanwhile in (
        ([10] * 63, []),
        ([10] * 64, []),
        ([10] * 200, []),
        ([10] * 60, [10] * 3),
        ([10] * 60, [10] * 4),
        ([LONGEST, LONGEST], []),
        ([LONGEST, LONGEST, 1], []),
        ([LONGEST, 384], [7808]),
        ([LONGEST, 384], [7808, 1]),
    ):
        for frames in before:
            bench.write(frames)
        first = bench.frame
        bench.meanwhile = [partial(bench.write, frames) for frames in meanwhile]
        told.append(bench.look()[0])
        assert bench.look() == (True, 48000, list(range(first, bench.frame)))
    assert told == [True, False, False, True, False, True, False, True, False]


def test_a_look_of_two_rates_torn_blocks_or_a_count_that_jumped_is_not_whole(
    bench: Bench,
) -> None:
    def torn() -> None:
        for back, frames in ((1, SAMPLES), (2, 2**32 - 1)):
            slot = 32 * ((bench.count - back) % BLOCKS)
            bench.put("blocks", "<I", frames, at=slot + 28)
        bench.write(480)

    def gone_back() -> None:
        bench.count -= 3
        bench.put("written", "<q", bench.count)

    def gone_back_meanwhile() -> None:
        bench.meanwhile = [gone_back]

    def a_week_ahead() -> None:
        bench.count += 60_000_000
        bench.put("written", "<q", bench.count)

    two_rates = partial(bench.write, 480, rate=44100)
    for spoil in (two_rates, torn, gone_back, gone_back_meanwhile, a_week_ahead):
        bench.write(480)
        bench.write(480)
        spoil()
        whole, _, pcm = bench.look()
        assert not whole
        assert len(pcm) <= SAMPLES
        bench.look()
        first = bench.frame
        bench.write(480)
        assert bench.look() == (True, 48000, list(range(first, bench.frame)))
