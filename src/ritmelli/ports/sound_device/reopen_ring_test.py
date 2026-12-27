import sys
import threading
from functools import partial
from pathlib import Path

import numpy as np
import pytest

from ritmelli.audio import effects as fx
from ritmelli.audio.messages import BLOCK, RATE, AudioEvent
from ritmelli.audio.ring import Ring
from ritmelli.audio.ring_test import NOW
from ritmelli.audio.run import meter, mute_voice, send_voice_preset
from ritmelli.kernel import Emit, Event
from ritmelli.ports.sound_device import effects, start
from ritmelli.ports.sound_device.reopen_test import closing, logged, started
from ritmelli.ports.sound_device.run import open_devices
from ritmelli.ports.sound_device.start import deliver
from ritmelli.ports.sound_device.start_test import UMC, Mapping, until
from ritmelli.ports.sound_device.start_test import layout as layout
from ritmelli.ports.sound_device.wasapi import Opened

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows audio devices")

REFUSED = OSError("Error opening OutputStream: Device unavailable")
ASKED = effects.OpenDevices(UMC, None)
BACK = fx.FilterReaderBack


@pytest.fixture
def mapping(monkeypatch: pytest.MonkeyPatch, layout: Path) -> Mapping:
    made = Mapping(layout, 0)
    readers = made.record["leitor"][0]
    readers["batida"], readers["ep"][:2] = NOW, (123, 1)
    monkeypatch.setattr(start, "tick_ms", lambda: int(readers["batida"].max()))
    monkeypatch.setattr("ritmelli.audio.sound.PUMP_HZ", 100)
    return made


def laps_run(mapping: Mapping, count: int) -> None:
    for _lap in range(count):
        mapping.record["batida_app"] = 0
        assert until(lambda: mapping.record["batida_app"][0] != 0)


def give_block(mapping: Mapping, *reading: bool, first: int = 0) -> None:
    readers = mapping.record["leitor"][0]
    laps_run(mapping, 3)
    readers["batida"][first:] += 1
    readers["dono"][: len(reading)] = reading
    laps_run(mapping, 3)


class Pump:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, mapping: Mapping) -> None:
        self.delivers, self.posted = threading.Event(), list[Event]()
        self.delivers.set()
        self._rate = mapping.record["voz_taxa"]
        monkeypatch.setattr(start, "deliver", self._deliver)

    def _deliver(self, event: AudioEvent, post: Emit) -> None:
        assert self.delivers.wait(1)
        deliver(event, post)

    def told(self) -> list[type[Event]]:
        self._rate += 1
        assert until(lambda: fx.MicRateChanged(int(self._rate[0])) in self.posted)
        new = BACK | fx.FilterReaderLost | effects.DevicesOpened | effects.DevicesFailed
        told = [type(event) for event in self.posted if isinstance(event, new)]
        self.posted.clear()
        return told


@pytest.mark.parametrize("during", [False, True])
def test_muted_a_game_that_joins_before_or_during_a_try_reads_the_last_mic_that_opened(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    mapping: Mapping,
    during: bool,
) -> None:
    log, ring = logged(monkeypatch), mapping.record
    in_the_try, after = list[set[tuple[int, int]]](), list[tuple[int, int]]()
    game = ring["leitor"][0]["dono"]

    def filter_reads() -> list[tuple[int, int]]:
        read = list[tuple[int, int]]()
        for _lap in range(3):
            laps_run(mapping, 1)
            read.append((int(ring["alvo"][0]), int(ring["sem_voz"][0])))
        return read

    def initialize() -> None:
        if during:
            filter_reads()
            game[0] = True
        in_the_try.append(set(filter_reads()))

    monkeypatch.setattr(sys.modules["sounddevice"], "_initialize", initialize)
    outcomes = [REFUSED, closing(log, 1), REFUSED, closing(log, 2)]
    started(monkeypatch, request, log, outcomes, [123, 0], mapping)
    mute_voice(fx.MuteVoice(on=True), list[Event]().append)
    assert until(lambda: ring["sem_voz"][0] == 1)
    for _try in range(3):
        game[0] = False
        assert until(lambda: (now := meter()) is not None and now.readers == 0)
        game[0] = not during
        open_devices(ASKED, list[Event]().append)
        after.append(filter_reads()[-1])
    assert in_the_try == [{(0, 1)}, {(123, 1)}, {(123, 1)}]
    assert after == [(123, 1), (123, 1), (0, 1)]


def test_a_loss_counted_in_a_reopen_is_not_told_after_it_and_a_later_one_is(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, mapping: Mapping
) -> None:
    log, pump = logged(monkeypatch), Pump(monkeypatch, mapping)
    post, stays = pump.posted.append, partial(give_block, mapping, True)

    def reader_leaves() -> None:
        pump.delivers.clear()
        give_block(mapping, False)

    def a_reader_joins_inside_a_lap_and_reads(laps: int) -> None:
        beat, reads, counts = Ring.heartbeat, iter([2] * laps), list[int]()

        def beats(ring: Ring, mute: bool) -> None:
            mapping.record["leitor"][0]["dono"][0] = next(reads, 0)
            beat(ring, mute)
            counts.append(len(ring.readers()))

        with monkeypatch.context() as patched:
            patched.setattr(Ring, "heartbeat", beats)
            laps_run(mapping, laps + 3)
        assert counts[: laps + 2] == [1] * laps + [0, 0]

    monkeypatch.setattr(sys.modules["sounddevice"], "_initialize", reader_leaves)
    outcomes = [closing(log, n) for n in range(4)] + [REFUSED]
    started(monkeypatch, request, log, outcomes, [123] * 4, mapping, post)
    give_block(mapping, True)
    assert pump.told() == [BACK]
    open_devices(ASKED, post)
    pump.delivers.set()
    assert pump.told() == [effects.DevicesOpened]
    a_reader_joins_inside_a_lap_and_reads(1)
    assert pump.told() == [BACK, fx.FilterReaderLost]
    pump.delivers.clear()
    give_block(mapping, True)
    open_devices(ASKED, post)
    a_reader_joins_inside_a_lap_and_reads(3)
    pump.delivers.set()
    assert pump.told() == [effects.DevicesOpened, BACK, fx.FilterReaderLost]
    monkeypatch.setattr(sys.modules["sounddevice"], "_initialize", stays)
    open_devices(ASKED, post)
    a_reader_joins_inside_a_lap_and_reads(1)
    assert pump.told() == [effects.DevicesOpened, BACK, fx.FilterReaderLost]
    pump.delivers.clear()
    give_block(mapping, True)
    open_devices(effects.OpenDevices(UMC, None, lane="devices.reader_reopen"), post)
    pump.delivers.set()
    assert pump.told() == [effects.DevicesFailed, BACK, fx.FilterReaderLost]


def test_a_reader_back_in_a_try_is_told_once_it_opens_and_not_when_it_fails(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, mapping: Mapping
) -> None:
    log, pump = logged(monkeypatch), Pump(monkeypatch, mapping)
    count = list[int]()
    post, queued, sd = pump.posted.append, Ring.queued, sys.modules["sounddevice"]

    def a_block_and_a_tone_after_the_count(ring: Ring) -> int:
        mapping.record["leitor"][0]["batida"] += 1
        mapping.record["leitor"][0]["dono"][2] = 2
        count.append(len(ring.readers()))
        mapping.record["leitor"][0]["dono"][2] = 0
        return queued(ring)

    monkeypatch.setattr(sd, "_initialize", partial(give_block, mapping, True))
    outcomes = [closing(log, 1), REFUSED, closing(log, 2)]
    started(monkeypatch, request, log, outcomes, [123, 123], mapping, post)
    open_devices(ASKED, post)
    give_block(mapping, False)
    assert pump.told() == [effects.DevicesFailed]
    open_devices(ASKED, post)
    give_block(mapping, first=1)
    assert pump.told() == [effects.DevicesOpened]
    monkeypatch.setattr(Ring, "queued", a_block_and_a_tone_after_the_count)
    give_block(mapping)
    assert count and set(count) == {1}
    assert pump.told() == [BACK]


def test_a_move_tells_the_loss_of_the_new_mic_and_none_of_the_old_one(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, mapping: Mapping
) -> None:
    log, pump = logged(monkeypatch), Pump(monkeypatch, mapping)
    post, readers = pump.posted.append, mapping.record["leitor"][0]
    close = partial(give_block, mapping)
    monkeypatch.setattr(sys.modules["sounddevice"], "_initialize", close)
    readers["ep"][0] = 0
    outcomes, targets = [closing(log, n) for n in range(3)], [0, 1, 789]
    started(monkeypatch, request, log, outcomes, targets, mapping, post)
    give_block(mapping, True, True)
    assert mapping.closed == 0
    readers["ep"][0] = 123
    open_devices(ASKED, post)
    give_block(mapping, first=2)
    assert pump.told() == [effects.DevicesOpened]
    give_block(mapping, True, True, True, first=2)
    assert pump.told() == [BACK]
    give_block(mapping, True, False, False)
    assert pump.told() == [fx.FilterReaderLost]
    give_block(mapping, True, True)
    assert pump.told() == [BACK]
    open_devices(ASKED, post)
    give_block(mapping)
    assert pump.told() == [effects.DevicesOpened]


def test_with_an_effect_on_the_voice_is_heard_in_an_opening_that_no_filter_reads(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, mapping: Mapping
) -> None:
    log, ring, posted = logged(monkeypatch), mapping.record, list[Event]()
    post, echo = posted.append, fx.SendVoicePreset(b"echo", b"")

    def is_heard(opened: Opened) -> bool:
        opened.device.from_mic(np.ones((BLOCK, 1), np.float32))
        return (now := meter()) is not None and now.mic > 0.5

    def effect_is_asked() -> None:
        give_block(mapping)
        asked = ring["preset_seq"][0] + 2
        send_voice_preset(echo, post)
        assert until(lambda: ring["preset_seq"][0] == asked)
        if ring["alvo"][0] == 123:
            ring["preset_feito"] = asked
        give_block(mapping)

    monkeypatch.setattr(sys.modules["sounddevice"], "_initialize", effect_is_asked)
    ring["voz_taxa"] = RATE
    opens, targets = [closing(log, n) for n in range(4)], [123, 0, 123, 123]
    stop = started(monkeypatch, request, log, opens, targets, mapping, post)
    effect_is_asked()
    assert until(lambda: fx.VoicePresetTaken(echo, 0, "none") in posted)
    for opened in opens[1:]:
        posted.clear()
        open_devices(ASKED, post)
        assert until(partial(is_heard, opened))
        assert until(lambda: fx.MicRateChanged(RATE) in posted)
    posted.clear()
    send_voice_preset(echo, post)
    asked = list[int]()
    for ms in (0, 49, 1, *[50] * 19):
        ring["leitor"][0]["batida"] += ms
        laps_run(mapping, 3)
        asked.append(int(ring["preset_seq"][0] - ring["preset_feito"][0]))
    assert asked == [2, 2, *range(4, 41, 2), 40]
    assert ring["preset"][0][: ring["preset_n"][0]].tobytes() == b"echo"
    ring["preset_feito"] = ring["preset_seq"]
    assert until(lambda: fx.VoicePresetTaken(echo, 0, "none") in posted)
    stop()
    assert ring["alvo"][0] == 0
