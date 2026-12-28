import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest.mock import create_autospec, patch

import pytest

from ritmelli.audio import effects as fx
from ritmelli.audio.messages import BLOCK, RingFailed
from ritmelli.audio.ring import Ring
from ritmelli.audio.ring_test import NOW
from ritmelli.audio.ring_voice_by_app_test import Doubled
from ritmelli.audio.run import mute_voice, send_voice_preset
from ritmelli.kernel import Event
from ritmelli.ports.sound_device import effects, run, start, wasapi, wasapi_test
from ritmelli.ports.sound_device.start_test import FFMPEG, UMC, Mapping, Pc, voiced
from ritmelli.ports.sound_device.start_test import layout as layout
from ritmelli.ports.sound_device.wasapi_test import HEADSET_OUT, REFUSED

BACK = fx.FilterReaderBack()
LOST = fx.FilterReaderLost()


def on_call(action: Callable[[], object]) -> Callable[..., object]:
    return lambda *_: action()


class Steps(start.Sound):
    def lap(self, seconds: float = 0.01) -> int:
        self._lap.run(max(0.0, self._lap.began) + seconds)
        return self._lap.readers

    def pump(self) -> None:
        while self._outbox:
            assert not isinstance(self._outbox[0], RingFailed)
            self._on_event(self._outbox.popleft())

    def stop(self) -> None:
        self._lap.close()


class Game(Mapping):
    request = effects.OpenDevices(UMC, HEADSET_OUT)

    def __init__(self, patch: pytest.MonkeyPatch, layout: Path, failed: bool) -> None:
        super().__init__(layout, 0)
        self.posted, self.sounds = list[Event](), list[Steps]()
        self.heard = list[tuple[int, int, int]]()
        self.slots = self.record["leitor"][0]
        self.slots["batida"], self.slots["ep"][:2] = NOW, (123, 1)
        self.owners = self.slots["dono"]
        microphone = OSError("InputStream") if failed else voiced(lambda: None)
        self.pc, self.sd = Pc(patch, self, microphone, 123), wasapi_test.Sd(4, 2)
        wasapi_test.no_com(patch)
        patch.setitem(sys.modules, "sounddevice", self.sd)
        patch.setattr(start, "tick_ms", lambda: int(self.slots["batida"].max()))
        patch.setattr(start, "Sound", Steps)
        self.chain: Callable[[], Doubled] = Doubled
        patch.setattr(start, "chain_of", lambda: on_call(lambda: self.chain()))
        record = create_autospec(Steps.start, side_effect=self.sounds.append)
        patch.setattr(Steps, "start", record)
        setup = start.SoundSetup(UMC, None, FFMPEG, layout, None, None, None)
        self.stop = start.start(lambda event: self.posted.append(event), setup)
        self.pc.open_devices.side_effect = wasapi.open_devices
        self.posted.clear()
        self.lap()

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

    def refuse(
        self, lane: str, scan: Callable[[], object] = lambda: None
    ) -> list[Event]:
        self.request = effects.OpenDevices(UMC, HEADSET_OUT, lane=lane)
        failed = effects.DevicesFailed(self.request, REFUSED)
        assert self.reopen(scan, None) == [failed]
        return self.told()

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
    opening = getattr(request, "param", "ready")
    if opening == "unmapped":
        with patch.object(start, "open_mapped", return_value=None):
            g = Game(monkeypatch, layout, False)
    else:
        g = Game(monkeypatch, layout, opening == "failed")
    yield g
    g.stop()
    assert g.closed == 1
    assert g.record["alvo"][0] == g.record["sem_voz"][0] == 0


@pytest.mark.parametrize("game", ["failed"], indirect=True)
def test_muted_as_a_game_joins_before_or_during_a_try(game: Game) -> None:
    mute_voice(fx.MuteVoice(on=True), game.posted.append)
    for before in (True, False):
        for target in (123, None, 0):
            assert game.lap(0) == 0
            game.owners[0] = before
            game.reopen(lambda: (game.lap(), game.read()), target)
            game.read()
        assert game.sounds[0].opening == 0
    assert game.heard == [(0, 0, 1), *[(1, 123, 1)] * 4, (0, 0, 1)] * 2
    mute_voice(fx.MuteVoice(on=False), game.posted.append)
    assert game.lap(0) == 0 and game.record["sem_voz"][0] == 1


def test_a_paused_reader_cannot_delay_mute_for_another_game(game: Game) -> None:
    def advance(*_: object) -> None:
        game.slots["batida"][0] += 1

    assert game.lap(1, 0, 2) == 2 and game.record["sem_voz"][0] == 0
    mute_voice(fx.MuteVoice(on=True), game.posted.append)
    with patch.object(Ring, "session_voice", advance):
        game.read()
    assert game.record["batida_app"][0] == NOW
    assert isinstance(game.reopen(game.read)[0], effects.DevicesOpened)
    game.read()
    assert game.heard == [(2, 123, 1)] * 3


@pytest.mark.parametrize("when", ["building", "waiting", "late"])
def test_a_new_choice_stops_writes_and_late_answers(game: Game, when: str) -> None:
    ring, off = game.record[0], fx.SendVoicePreset(b"", b"")

    def replace() -> Doubled:
        send_voice_preset(off, game.posted.append)
        return Doubled()

    data = b"" if when == "late" else b"echo"
    send_voice_preset(fx.SendVoicePreset(data, b"app"), game.posted.append)
    if when == "building":
        game.chain = replace
    assert game.lap(1) == 1 and game.told(1, 0, 2) == [BACK]
    if when != "building":
        send_voice_preset(off, game.posted.append)
    if when == "late":
        ring["preset_feito"] = ring["preset_seq"]
    seq = 0 if when == "building" else 2
    for ms in (0, 50, 50, 50):
        game.slots["batida"] += ms
        assert game.lap() == 2 and (ring["preset_seq"], ring["sem_voz"]) == (seq, 0)
    assert game.told(0, 0, 0) == [LOST] and game.told(0) == []
    assert (ring["preset_seq"], ring["preset_n"]) == (seq + 2, 0)
    ring["preset_feito"] = seq + 2
    assert game.told(0) == [fx.VoicePresetTaken(off, 0, "none")]
