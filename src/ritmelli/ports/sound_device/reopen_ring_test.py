import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest.mock import create_autospec, patch

import numpy as np
import pytest

from ritmelli.audio import effects as fx
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.ring import Ring
from ritmelli.audio.ring_test import NOW
from ritmelli.audio.ring_voice_by_app_test import Doubled
from ritmelli.audio.run import meter, mute_voice, send_test_tone, send_voice_preset
from ritmelli.kernel import Event
from ritmelli.ports.sound_device import effects, run, start, wasapi, wasapi_test
from ritmelli.ports.sound_device.start_test import FFMPEG, UMC, Mapping, Pc, voiced
from ritmelli.ports.sound_device.start_test import layout as layout
from ritmelli.ports.sound_device.tuning import PRESET_AGAIN_MS, PRESET_ASKS
from ritmelli.ports.sound_device.wasapi_test import HEADSET_OUT, REFUSED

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


@pytest.mark.parametrize("game", [True], indirect=True)
def test_muted_as_a_game_joins_before_or_during_a_try(game: Game) -> None:
    mute_voice(fx.MuteVoice(on=True), game.posted.append)
    for before in (True, False):
        for target in (123, None, 0):
            assert game.lap(0) == 0
            game.owners[0] = before
            game.reopen(lambda: (game.lap(), game.read()), target)
            game.read()
    assert game.heard == [(0, 0, 1), *[(1, 123, 1)] * 4, (0, 0, 1)] * 2


def test_a_paused_reader_cannot_delay_mute_for_another_game(game: Game) -> None:
    assert game.lap(1, 0, 2) == 2 and game.record["sem_voz"][0] == 0
    mute_voice(fx.MuteVoice(on=True), game.posted.append)
    game.read()
    assert isinstance(game.reopen(game.read)[0], effects.DevicesOpened)
    game.read()
    assert game.heard == [(2, 123, 1)] * 3


def test_only_readers_active_after_opening_start_recovery(game: Game) -> None:
    with patch.object(Ring, "heartbeat", on_call(lambda: game.owners.put(0, 2))):
        assert game.lap() == 1 and game.told() == [BACK]
    game.lap(0)
    game.reopen(game.lap)
    assert game.told() == [] and game.lap(3) == 1
    game.reopen(lambda: game.read(4, ms=1))

    with patch.object(Ring, "_alive", on_call(lambda: game.owners.put(0, 0) or [0])):
        assert game.lap() == 1
    assert game.told(0) == [] and game.lap(5) == 1
    send_test_tone(tone := fx.SendTestTone(), game.posted.append)
    assert game.lap(0) == 0 and game.told(0) == [BACK, LOST, fx.ToneSent(tone, 0)]
    game.request = effects.OpenDevices(UMC, HEADSET_OUT, lane="devices.reader_reopen")
    refused = [effects.DevicesFailed(game.request, REFUSED)]
    assert game.told(6) == [BACK] and game.reopen(game.lap, None) == refused
    assert game.told() == [LOST] and game.told(0) == []

    def busy(**settings: object) -> wasapi_test.Stream:
        assert game.sd.streams[-1].state == "open"
        assert game.lap(reader, 0, 9) == 1 + bool(reader)
        return wasapi_test.Sd.OutputStream(game.sd, **settings)

    with patch.object(game.sd, "OutputStream", busy):
        for reader, events in ((0, []), (0, []), (0, []), (7, [BACK, LOST]), (7, [])):
            game.slots["batida"][0] += 1
            assert game.told(reader, 0, 0) == []
            assert game.reopen(game.lap, None) == refused
            assert game.sd.streams[-1].state == "closed" and game.told(reader) == events
    assert game.told(0, 0, 0) == [] and game.told(8) == []
    game.reopen(game.lap)
    game.slots["batida"][0] += 1
    assert game.told(8) == [BACK] and game.told(0) == [LOST]
    assert game.reopen(game.lap, None) == refused and game.told() == []


def test_a_tone_counts_its_block_without_changing_recovery(game: Game) -> None:
    game.lap(2)
    game.reopen(game.lap, None)
    assert game.told() == [BACK, LOST]
    game.reopen(lambda: game.lap(1))
    game.slots["batida"][1:] += 1
    assert game.told(1) == []
    tone, queued, changes = fx.SendTestTone(), Ring.queued, iter(((1, 2), (0, 0)))

    def after_first_block(ring: Ring) -> int:
        if (frames := queued(ring)) == BLOCK:
            game.owners[0], game.owners[2] = next(changes)
            send_test_tone(tone, game.posted.append)
        return frames

    with patch.object(Ring, "queued", after_first_block):
        for _ in range(2):
            game.slots["lido"][:] = game.record["escrito"][0]
            game.lap(1, 0, 0)
    assert game.told(0) == [BACK, fx.ToneSent(tone, 2), fx.ToneSent(tone, 0), LOST]


def test_a_move_tells_only_the_loss_on_the_new_mic(game: Game) -> None:
    sound, snapshot = game.sounds[0], game.sounds[0].snapshot
    assert snapshot is not None
    sound.snapshot = lambda: snapshot() if sound.mapping.locked() else pytest.fail()
    assert game.told(1, 1) == [BACK]

    def switch(*_: object) -> None:
        game.reopen(lambda: None, 1)
        game.slots["batida"][0] += 10

    with patch.object(Ring, "session_voice", switch):
        assert game.lap() == 1 and game.record["batida_app"][0] == NOW
    game.slots["batida"][2:] += 1
    assert game.told(1, 1) == [] and game.told(1, 1, 2) == [BACK]
    assert game.told(1, 0, 0) == [LOST] and game.told(1, 1) == [BACK]
    sound.snapshot = pytest.fail
    game.reopen(game.lap, 0)
    game.slots["ep"][0] = 0
    assert game.told(1, 1) == [] and game.closed == 0


def test_an_effect_retries_and_monitoring_survives_a_move(game: Game) -> None:
    ring, echo = game.record, fx.SendVoicePreset(b"echo", b"app")
    ring["voz_taxa"] = RATE
    assert game.told(1) == [fx.MicRateChanged(RATE), BACK]
    for _ in range(2):
        game.reopen(game.lap, None)
    send_voice_preset(echo, game.posted.append)
    game.slots["lido"][0] = ring["escrito"][0]
    assert game.lap() == game.lap() == 1
    ring["preset_feito"] = ring["preset_seq"]
    assert game.told(0) == [fx.VoicePresetTaken(echo, 0, "none")]
    for target in (0, 123, 123):
        game.reopen(game.lap, target)
        for _ in range(8):
            game.sd.streams[-2].settings["callback"](np.ones((BLOCK, 1), np.float32))
            game.lap()
        assert (now := meter()) is not None and now.mic > 0.5
        assert game.told() == [fx.MicRateChanged(RATE)]
    ring["preset_seq"] = ring["preset_feito"] = 0xFFFFFFFC
    send_voice_preset(echo, game.posted.append)
    game.lap()
    asked = list[int]()
    gap, window = int(PRESET_AGAIN_MS), game.layout.constants["MICFX_APP_MS"]
    for ms in (0, gap - 1, 1, *[gap] * (window // gap - 1)):
        game.slots["batida"] += ms
        game.lap()
        asked.append(int(ring["preset_seq"][0]))
    last = 2 * (int(PRESET_ASKS) - 1)
    assert asked == [0xFFFFFFFE, 0xFFFFFFFE, *range(2, last + 1, 2), last]
    assert ring["preset"][0][: ring["preset_n"][0]].tobytes() == b"echo"
    ring["preset_erro"], ring["preset_feito"] = 3, ring["preset_seq"]
    assert game.told(0) == [fx.VoicePresetTaken(echo, 3, "chain")]
    assert ring["sem_voz"][0] == 1
