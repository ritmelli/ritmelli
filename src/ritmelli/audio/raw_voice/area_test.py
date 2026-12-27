import json
import struct
from collections.abc import Callable
from functools import partial
from types import SimpleNamespace

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.raw_voice import area
from ritmelli.audio.raw_voice.area import Area, AreaLayout, RawLook
from ritmelli.audio.ring import Layout, Ring
from ritmelli.audio.ring_test import opened
from ritmelli.audio.ring_test import text as text

BLOCKS = 64
SAMPLES = 32768
LONGEST = 8192
MIC = 2568488211
OTHER = 25684882
BOOT = 5_000_000_000


class Bench:
    """The app on a ring and the filter on an area that the reader cannot write. Each
    sample is its own frame number. The ring gets voice of another microphone too."""

    def __init__(self, ring_text: str, area_text: str) -> None:
        self.now = BOOT
        _, self.app = opened(ring_text)
        ring = self.app.view(np.uint8), Layout.parse(ring_text)
        self.ring = Ring(*ring, lambda: self.now)
        self.app["alvo"], self.app["pista_reservado"], self.app["voz"] = MIC, 7, 0.5
        self.layout, data = AreaLayout.parse(area_text), json.loads(area_text)
        self.memory = np.zeros(self.layout.size, np.uint8)
        fields = data["RawVoiceArea"]["fields"]
        self.offsets = {field["name"]: field["offset"] for field in fields}
        self.put("magic", "<II", data["magic"], data["version"])
        self.frame, self.count = 3 * SAMPLES + 298, 3 * BLOCKS - 6
        self.write(480)
        self.area = self.opened()
        self.meanwhile: list[Callable[[], None]] = []
        self.looks: list[tuple[NDArray[np.float32], list[float]]] = []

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
        self.put("written", "<q", self.count)

    def everything_changes(self) -> None:
        self.app["alvo"], self.app["pista_reservado"] = OTHER, 8
        self.ring.heartbeat(False)
        self.write(480, 8, OTHER)
        self.now += 7

    def look(self) -> tuple[bool, int, list[float]]:
        self.app["voz_escrito"] += 480
        look = self.area.raw_voice()
        assert (look.stranger, look.pcm.dtype) == (False, np.float32)
        assert len(look.pcm) <= SAMPLES // 2
        self.looks.append((look.pcm, look.pcm.tolist()))
        assert all(pcm.tolist() == said for pcm, said in self.looks)
        return look.whole, look.rate, look.pcm.tolist()


@pytest.fixture
def area_text(pytestconfig: pytest.Config) -> str:
    layout = pytestconfig.rootpath / "filter/abi/raw_voice.layout.json"
    return layout.read_text("utf-8")


@pytest.fixture
def bench(text: str, area_text: str, monkeypatch: pytest.MonkeyPatch) -> Bench:
    made = Bench(text, area_text)

    def copied(views: tuple[NDArray[np.float32], ...]) -> NDArray[np.float32]:
        while made.meanwhile:
            made.meanwhile.pop(0)()
        return np.concatenate(views)

    monkeypatch.setattr(area, "np", SimpleNamespace(concatenate=copied))
    return made


def test_an_area_of_another_form_magic_or_version_is_refused(
    area_text: str, bench: Bench
) -> None:
    for old, new, said in (
        ('"rate", "offset": 24, "size": 4', '"rate", "offset": 24, "size": 8', "rate"),
        ('"size": 131072', '"size": 131068', "samples"),
        ('"written", "offset": 133144', '"written", "offset": 133148', "written"),
        ('"RAW_VOICE_BLOCKS": 64', '"RAW_VOICE_BLOCKS": 65', "blocks"),
        ('"RAW_VOICE_SAMPLES": 32768', '"RAW_VOICE_SAMPLES": 32760', "samples"),
    ):
        with pytest.raises(ValueError, match=f"^{said}: "):
            AreaLayout.parse(area_text.replace(old, new))
    data = json.loads(area_text)
    magic, version = data["magic"], data["version"]
    for one, of in ((magic, version + 1), (magic, version - 1), (0, version)):
        bench.put("magic", "<II", one, of)
        said = f"magic {one:#x} and version {of}, the layout {magic:#x} and {version}"
        with pytest.raises(ValueError, match=f"^the raw voice area has {said}$"):
            bench.opened()
    wanted = data["map"], data["RawVoiceArea"]["size"]
    assert (bench.layout.map, bench.layout.size) == wanted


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
    bench.app["alvo"], bench.app["pista_reservado"] = OTHER, 3_000_000_000
    first = bench.frame
    bench.write(480, rate=44100)
    bench.write(512, 3_000_000_000, OTHER, rate=16000)
    assert bench.look() == (True, 16000, list(range(first + 480, first + 992)))
    bench.write(480, 3_000_000_000 - 65536, OTHER)
    for mic in (OTHER + 1, OTHER + 65536):
        bench.write(480, 3_000_000_000, mic)
    assert bench.look() == (True, 16000, [])


def test_what_the_app_says_comes_from_the_ring_and_the_rest_from_the_area(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    def said(look: RawLook) -> tuple[object, ...]:
        assert look.ring[:3] == look[:3]
        return *look[:6], len(look.pcm), *look.ring[3:]

    bench.app["voz_batida"] = BOOT - 900
    bench.app["leitor"][0]["dono"][0] = 5
    bench.app["leitor"][0]["batida"][0] = BOOT
    bench.ring.heartbeat(False)
    bench.now += 40
    bench.write(480)
    bench.now += 13
    assert said(bench.area.raw_voice()) == (7, MIC, 53, 13, (3,), False, 480, 953, True)
    bench.app["alvo"], bench.app["pista_reservado"] = OTHER, 0
    bench.ring.heartbeat(True)
    bench.put("owner", "<I", 0)
    bench.now += 2
    assert said(bench.area.raw_voice()) == (0, OTHER, 2, 15, (0,), False, 0, 955, True)
    bench.app["alvo"], bench.app["pista_reservado"] = MIC, 7
    bench.write(480)
    bench.now += 30
    bench.meanwhile = [
        partial(bench.put, "owner", "<I", 4_000_000_000),
        partial(bench.put, "owner_beat", "<q", bench.now),
    ]
    waiting = bench.area.raw_voice()
    assert (waiting.source, waiting.voice_ms) == ((4_000_000_000,), 30)
    bench.memory[bench.offsets["owner"] :] = bench.count = 0
    bench.area = bench.opened()
    unwritten = bench.area.raw_voice()
    assert (unwritten.whole, unwritten.voice_ms) == (True, bench.now)
    bench.write(480)
    bench.now += 30
    bench.write(441, 6)
    bench.put("owner", "<IIq", 0, 0, BOOT)
    bench.now += 5
    assert said(bench.area.raw_voice()) == (7, MIC, 67, 5, (0,), False, 480, 1020, True)
    bench.write(480)
    bench.now += 9
    bench.meanwhile = [bench.everything_changes]
    assert said(bench.area.raw_voice()) == (7, MIC, 76, 7, (3,), False, 480, 1029, True)
    bench.app["alvo"], bench.app["pista_reservado"] = MIC, 7
    bench.write(441)
    read, changes = bench.ring.voice_state, bench.everything_changes
    monkeypatch.setattr(bench.ring, "voice_state", lambda: (read(), changes())[0])
    assert said(bench.area.raw_voice()) == (7, MIC, 7, 7, (3,), False, 441, 1036, True)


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
        assert not bench.look()[0]
        assert bench.look()[1:] == (44100 if spoil is two_rates else 48000, [])
        first = bench.frame
        bench.write(480)
        assert bench.look() == (True, 48000, list(range(first, bench.frame)))
