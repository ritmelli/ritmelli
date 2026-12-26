import contextlib
import sys
from collections.abc import Iterator

import pytest

from ritmelli.audio import run
from ritmelli.audio.effects import MuteVoice
from ritmelli.audio.messages import BLOCK
from ritmelli.audio.ring_test import NOW
from ritmelli.kernel import Event
from ritmelli.ports.sound_device import start
from ritmelli.ports.sound_device.reopen_test import closing, logged, started
from ritmelli.ports.sound_device.start_test import UMC, Mapping, until
from ritmelli.ports.sound_device.wasapi import Opened

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows audio devices")


@pytest.mark.parametrize("game", [True, False])
def test_muted_a_game_keeps_the_last_mic_that_opened_while_no_device_is_open(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, game: bool
) -> None:
    log, read = logged(monkeypatch), list[tuple[int, int]]()
    mapping = Mapping(request.config.rootpath / "filter/abi/ring.layout.json", 0)
    ring, reader = mapping.record, mapping.record["leitor"][0]
    reader["dono"][0], reader["batida"][0], reader["ep"][0] = game, NOW, 123

    def play() -> int:
        reader["lido"][0] = ring["escrito"][0] - BLOCK
        return NOW

    def filter_reads() -> None:
        for _lap in range(3):
            ring["batida_app"] = 0
            assert until(lambda: ring["batida_app"][0] != 0)
        read.append((int(ring["alvo"][0]), int(ring["sem_voz"][0])))

    refused = OSError("Error opening OutputStream: Device unavailable")

    def outcomes() -> Iterator[Opened | Exception]:
        yield refused
        for outcome in (refused, closing(log, 1), refused, closing(log, 2)):
            filter_reads()
            yield outcome

    monkeypatch.setattr(start, "tick_ms", play)
    stop = started(monkeypatch, request, log, outcomes(), [123, 0], mapping)
    run.mute_voice(MuteVoice(on=True), list[Event]().append)
    assert until(lambda: ring["sem_voz"][0] == 1)
    for _reopen in range(4):
        with contextlib.suppress(OSError):
            start.reopen(UMC, None)
        filter_reads()
    stop()
    during, after, kept = read[::2], read[1::2], 123 if game else 0
    assert during == [(0, 1), (0, 1), (kept, 1), (kept, 1)]
    assert after == [(0, 1), (123, 1), (123, 1), (0, 1)]
