import sys
import time
from functools import partial
from threading import current_thread, main_thread

import pytest

from ritmelli.audio.effects import (
    FilterReaderBack,
    FilterReaderLost,
    MicRateChanged,
    MuteVoice,
)
from ritmelli.audio.ring_test import NOW
from ritmelli.audio.run import meter, mute_voice
from ritmelli.kernel import Event
from ritmelli.ports.sound_device import start
from ritmelli.ports.sound_device.effects import (
    DevicesFailed,
    DevicesOpened,
    OpenDevices,
)
from ritmelli.ports.sound_device.reopen_test import closing, logged, started
from ritmelli.ports.sound_device.run import open_devices
from ritmelli.ports.sound_device.start_test import UMC, Mapping, until

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows audio devices")

REFUSED = OSError("Error opening OutputStream: Device unavailable")
ASKED = OpenDevices(UMC, None)


@pytest.fixture
def mapping(monkeypatch: pytest.MonkeyPatch, pytestconfig: pytest.Config) -> Mapping:
    monkeypatch.setattr(start, "tick_ms", lambda: NOW)
    monkeypatch.setattr("ritmelli.audio.sound.PUMP_HZ", 100)
    made = Mapping(pytestconfig.rootpath / "filter/abi/ring.layout.json", 0)
    readers = made.record["leitor"][0]
    readers["batida"], readers["ep"][:2] = NOW, (123, 456)
    return made


def laps_are_told(mapping: Mapping, posted: list[Event]) -> None:
    rate = mapping.record["voz_taxa"]
    for _lap in range(2):
        rate += 1
        assert until(partial(posted.__contains__, MicRateChanged(int(rate[0]))))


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
            ring["batida_app"] = 0
            assert until(lambda: ring["batida_app"][0] != 0)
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
    mute_voice(MuteVoice(on=True), list[Event]().append)
    assert until(lambda: ring["sem_voz"][0] == 1)
    for _try in range(3):
        game[0] = False
        assert until(lambda: (now := meter()) is not None and now.readers == 0)
        game[0] = not during
        open_devices(ASKED, list[Event]().append)
        after.append(filter_reads()[-1])
    assert in_the_try == [{(0, 1)}, {(123, 1)}, {(123, 1)}]
    assert after == [(123, 1), (123, 1), (0, 1)]


def test_a_reader_back_in_a_try_is_told_once_it_opens_and_before_a_later_loss(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, mapping: Mapping
) -> None:
    log, posted = logged(monkeypatch), list[Event]()
    reader = mapping.record["leitor"][0]["dono"]

    def game(reads: bool) -> None:
        reader[0] = reads
        laps_are_told(mapping, posted)

    def post(event: Event) -> None:
        if event == FilterReaderBack() and current_thread() is main_thread():
            reader[0] = False
            time.sleep(0.05)
        posted.append(event)

    turns = iter([True, False, True, True])
    portaudio = sys.modules["sounddevice"]
    monkeypatch.setattr(portaudio, "_initialize", lambda: game(next(turns)))
    outcomes = [closing(log, 1), REFUSED, *(closing(log, n) for n in (2, 3, 4))]
    targets = [123, 123, 123, 0]
    started(monkeypatch, request, log, outcomes, targets, mapping, post)
    game(True)
    game(False)
    for _try in range(4):
        open_devices(ASKED, post)
        laps_are_told(mapping, posted)
    back, lost, opened = FilterReaderBack, FilterReaderLost, DevicesOpened
    kinds = back | lost | opened | DevicesFailed
    told = [type(event) for event in posted if isinstance(event, kinds)]
    assert told == [back, lost, DevicesFailed, opened, opened, back, lost, opened]


def test_a_loss_is_told_only_of_the_open_mic_also_after_a_move_that_never_counts_zero(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, mapping: Mapping
) -> None:
    log, posted, losses = logged(monkeypatch), list[Event](), list[int]()
    readers = mapping.record["leitor"][0]

    def lost() -> int:
        laps_are_told(mapping, posted)
        return posted.count(FilterReaderLost())

    readers["dono"][:2], readers["ep"][0] = True, 0
    outcomes = [closing(log, n) for n in range(4)]
    targets = [0, 123, 456, 789]
    started(monkeypatch, request, log, outcomes, targets, mapping, posted.append)
    losses.append(lost())
    readers["ep"][0] = 123
    losses.append(lost())
    open_devices(ASKED, posted.append)
    losses.append(lost())
    open_devices(ASKED, posted.append)
    losses.append(lost())
    readers["dono"][1] = False
    losses.append(lost())
    readers["dono"][1] = True
    losses.append(lost())
    open_devices(ASKED, posted.append)
    losses.append(lost())
    assert losses == [0, 0, 0, 0, 1, 1, 1]
