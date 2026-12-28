import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest.mock import create_autospec, patch

import pytest

from ritmelli.audio import effects as fx
from ritmelli.audio.messages import BLOCK
from ritmelli.audio.ring_test import NOW
from ritmelli.audio.ring_voice_by_app_test import Doubled
from ritmelli.audio.run import mute_voice
from ritmelli.kernel import Event
from ritmelli.ports.sound_device import effects, run, start, wasapi, wasapi_test
from ritmelli.ports.sound_device.start_test import FFMPEG, UMC, Mapping, Pc, voiced
from ritmelli.ports.sound_device.start_test import layout as layout
from ritmelli.ports.sound_device.wasapi_test import HEADSET_OUT

BACK = fx.FilterReaderBack()
LOST = fx.FilterReaderLost()


def on_call(action: Callable[[], object]) -> Callable[..., object]:
    return lambda *_: action()


class Steps(start.Sound):
    def lap(self) -> int:
        self._lap.run(max(0.0, self._lap.began) + 0.01)
        return self._lap.readers

    def pump(self) -> None:
        while self._outbox:
            self._on_event(self._outbox.popleft())

    def stop(self) -> None:
        self._lap.close()


class Game(Mapping):
    request = effects.OpenDevices(UMC, HEADSET_OUT)

    def __init__(self, patch: pytest.MonkeyPatch, layout: Path, fail: bool) -> None:
        super().__init__(layout, 0)
        self.posted, self.sounds = list[Event](), list[Steps]()
        self.heard = list[tuple[int, int, int]]()
        self.slots = self.record["leitor"][0]
        self.slots["batida"], self.slots["ep"][:2] = NOW, (123, 1)
        self.owners = self.slots["dono"]
        first = OSError("Error opening InputStream") if fail else voiced(lambda: None)
        self.pc, self.sd = Pc(patch, self, first, 123), wasapi_test.Sd(4, 2)
        wasapi_test.no_com(patch)
        patch.setitem(sys.modules, "sounddevice", self.sd)
        patch.setattr(start, "tick_ms", lambda: int(self.slots["batida"].max()))
        patch.setattr(start, "Sound", Steps)
        patch.setattr(start, "chain_of", lambda: on_call(Doubled))
        record = create_autospec(Steps.start, side_effect=self.sounds.append)
        patch.setattr(Steps, "start", record)
        setup = start.SoundSetup(UMC, None, FFMPEG, layout, None, None, None)
        self.stop = start.start(lambda event: self.posted.append(event), setup)
        self.pc.open_devices.side_effect = wasapi.open_devices
        self.posted.clear()
        self.lap()

    def close(self) -> None:
        assert self.sounds[0].mapping.locked()
        super().close()

    def lap(self, *reading: int) -> int:
        self.owners[: len(reading)] = reading
        return self.sounds[0].lap()

    def read(self, owner: int = 1, ms: int = 10) -> None:
        ring = self.record[0]
        self.heard.append((self.lap(owner), ring["alvo"], ring["sem_voz"]))
        self.slots["lido"][0] = min(ring["escrito"], self.slots["lido"][0] + BLOCK)
        self.slots["batida"][0] += ms

    def reopen(self, scan: Callable[[], object], mic: int | None = 123) -> list[Event]:
        self.sd.refused, self.pc.target_of_mic.side_effect = int(mic is None), [mic]
        replies = list[Event]()
        with patch.object(start, "rescan", on_call(scan)):
            run.open_devices(self.request, replies.append)
        return replies

    def told(self, *reading: int) -> list[Event]:
        if reading:
            self.lap(*reading)
        self.sounds[0].pump()
        told, self.posted = self.posted, []
        return told


@pytest.fixture
def game(
    monkeypatch: pytest.MonkeyPatch, layout: Path, request: pytest.FixtureRequest
) -> Iterator[Game]:
    g = Game(monkeypatch, layout, getattr(request, "param", False))
    yield g
    g.stop()
    assert g.sounds[0].snapshot is None and g.closed == 1
    assert g.record["alvo"][0] == g.record["sem_voz"][0] == 0


def test_a_paused_reader_cannot_delay_mute_for_another_game(game: Game) -> None:
    assert game.lap(1, 0, 2) == 2 and game.record["sem_voz"][0] == 0
    mute_voice(fx.MuteVoice(on=True), game.posted.append)
    game.read()
    assert isinstance(game.reopen(game.read)[0], effects.DevicesOpened)
    game.read()
    assert game.heard == [(2, 123, 1)] * 3
