import contextlib
import sys
from unittest import mock

import pytest

from ritmelli.audio import run
from ritmelli.audio.effects import (
    FilterReaderBack,
    FilterReaderLost,
    MicRateChanged,
    MuteVoice,
)
from ritmelli.audio.ring_test import NOW
from ritmelli.kernel import Event
from ritmelli.ports.sound_device import start
from ritmelli.ports.sound_device.reopen_test import closing, logged, started
from ritmelli.ports.sound_device.start_test import UMC, Mapping, until

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows audio devices")

REFUSED = OSError("Error opening OutputStream: Device unavailable")


@pytest.fixture
def mapping(monkeypatch: pytest.MonkeyPatch, pytestconfig: pytest.Config) -> Mapping:
    monkeypatch.setattr(start, "tick_ms", lambda: NOW)
    made = Mapping(pytestconfig.rootpath / "filter/abi/ring.layout.json", 0)
    reader = made.record["leitor"][0]
    reader["batida"][0], reader["ep"][0] = NOW, 123
    return made


@pytest.mark.parametrize("game", [True, False])
def test_muted_a_game_keeps_the_last_mic_that_opened_while_no_device_is_open(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    mapping: Mapping,
    game: bool,
) -> None:
    log, read, ring = logged(monkeypatch), list[tuple[int, int]](), mapping.record
    ring["leitor"][0]["dono"][0] = game

    def filter_reads() -> None:
        for _lap in range(3):
            ring["batida_app"] = 0
            assert until(lambda: ring["batida_app"][0] != 0)
        read.append((int(ring["alvo"][0]), int(ring["sem_voz"][0])))

    reread = mock.Mock(side_effect=[None, None, OSError("PortAudio"), None])

    def initialize() -> None:
        filter_reads()
        reread()

    monkeypatch.setattr(sys.modules["sounddevice"], "_initialize", initialize)
    outcomes = [REFUSED, REFUSED, closing(log, 1), closing(log, 2)]
    started(monkeypatch, request, log, outcomes, [123, 0], mapping)
    run.mute_voice(MuteVoice(on=True), list[Event]().append)
    assert until(lambda: ring["sem_voz"][0] == 1)
    for _reopen in range(4):
        with contextlib.suppress(OSError):
            start.reopen(UMC, None)
        filter_reads()
    during, after, kept = read[::2], read[1::2], 123 if game else 0
    assert during == [(0, 1), (0, 1), (kept, 1), (kept, 1)]
    assert after == [(0, 1), (123, 1), (123, 1), (0, 1)]


def test_a_reader_lost_or_back_is_told_only_while_the_mic_it_reads_is_open(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, mapping: Mapping
) -> None:
    log, posted, ring = logged(monkeypatch), list[Event](), mapping.record
    reader = ring["leitor"][0]

    def lap_is_told() -> None:
        ring["voz_taxa"] += 1
        rate = MicRateChanged(int(ring["voz_taxa"][0]))
        assert until(lambda: rate in posted)

    def game(*turns: bool) -> None:
        for reads in turns:
            reader["lido"][0], reader["dono"][0] = ring["escrito"][0], reads
            lap_is_told()
            lap_is_told()

    monkeypatch.setattr("ritmelli.audio.sound.PUMP_HZ", 100)
    outcomes = [closing(log, 1), REFUSED, *(closing(log, n) for n in (2, 3, 4))]
    targets = [123, 0, 123, 456]
    started(monkeypatch, request, log, outcomes, targets, mapping, posted.append)
    game(True, False, True)
    with contextlib.suppress(OSError):
        start.reopen(UMC, None)
    game(False, True)
    for mic in ("without a filter", UMC, "with a filter nobody reads"):
        start.reopen(mic, None)
        lap_is_told()
        lap_is_told()
    back, lost = FilterReaderBack, FilterReaderLost
    told = [type(event) for event in posted if isinstance(event, back | lost)]
    assert told == [back, lost, back, back]
