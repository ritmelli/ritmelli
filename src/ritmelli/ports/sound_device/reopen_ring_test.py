import sys
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from ritmelli.audio import effects as fx
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.ring import Ring
from ritmelli.audio.ring_test import NOW
from ritmelli.audio.run import meter, mute_voice, send_test_tone, send_voice_preset
from ritmelli.kernel import Event
from ritmelli.ports.sound_device import effects, start
from ritmelli.ports.sound_device.reopen_test import closing, logged
from ritmelli.ports.sound_device.run import open_devices
from ritmelli.ports.sound_device.start_test import FFMPEG, UMC, Mapping, Pc
from ritmelli.ports.sound_device.start_test import layout as layout

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows audio devices")

REFUSED = OSError("Error opening OutputStream: Device unavailable")
BACK = fx.FilterReaderBack()
LOST = fx.FilterReaderLost()


class Steps(start.Sound):
    now = 0.0

    def lap(self) -> int:
        self.now += 0.01
        self._lap.run(self.now)
        return self._lap.readers

    def pump(self) -> None:
        while self._outbox:
            self._on_event(self._outbox.popleft())

    def stop(self) -> None:
        self._lap.close()


class Game(Mapping):
    def __init__(self, patch: pytest.MonkeyPatch, layout: Path) -> None:
        super().__init__(layout, 0)
        self.patch, self.log = patch, logged(patch)
        self.posted = list[Event]()
        self.slots = self.record["leitor"][0]
        self.slots["batida"], self.slots["ep"][:2] = NOW, (123, 1)
        self.owners = self.slots["dono"]
        self.opened = closing(self.log, 0)
        self.pc = Pc(patch, self, self.opened, 123)
        self.setup = start.SoundSetup(UMC, None, FFMPEG, layout, None, None, None)
        self.sounds = list[Steps]()
        self.stop: Callable[[], None] = lambda: None
        patch.setattr(start, "tick_ms", lambda: int(self.slots["batida"].max()))
        patch.setattr(start, "Sound", Steps)

        def started(sound: Steps) -> None:
            self.sounds.append(sound)
            sound.lap()

        patch.setattr(Steps, "start", started)

    def begin(self, target: int = 123) -> None:
        self.pc.target_of_mic.side_effect = [target]
        self.stop = start.start(self.posted.append, self.setup)

    def lap(self, *reading: int) -> int:
        self.owners[: len(reading)] = reading
        return self.sounds[0].lap()

    def reopen(self, during: Callable[[], object], target: int | None = 123) -> None:
        self.opened = closing(self.log, 1)
        self.pc.open_devices.side_effect = [REFUSED if target is None else self.opened]
        self.pc.target_of_mic.side_effect = [target]
        self.patch.setattr(sys.modules["sounddevice"], "_initialize", during)
        open_devices(effects.OpenDevices(UMC, None), self.posted.append)
        result = effects.DevicesFailed if target is None else effects.MicChecked
        assert isinstance(self.posted[-1], result)

    def told(self) -> Sequence[Event]:
        self.sounds[0].pump()
        news = fx.FilterReaderBack | fx.FilterReaderLost | fx.ToneSent
        told = [e for e in self.posted if isinstance(e, news)]
        self.posted.clear()
        return told


@pytest.fixture
def game(monkeypatch: pytest.MonkeyPatch, layout: Path) -> Iterator[Game]:
    made = Game(monkeypatch, layout)
    yield made
    if not made.closed:
        made.stop()
    assert made.closed == 1 and made.record["alvo"][0] == 0


@pytest.mark.parametrize("during", [False, True])
def test_muted_as_a_game_joins_before_or_during_a_try(game: Game, during: bool) -> None:
    game.pc.open_devices.side_effect = [REFUSED]
    game.begin()
    mute_voice(fx.MuteVoice(on=True), game.posted.append)
    heard = list[tuple[int, int]]()

    def read() -> None:
        game.lap()
        heard.append((int(game.record["alvo"][0]), int(game.record["sem_voz"][0])))

    def initialize() -> None:
        if during:
            game.lap()
            game.owners[0] = 1
        read()

    for target in (123, None, 0):
        assert game.lap(0) == 0
        game.owners[0] = not during
        game.reopen(initialize, target)
        read()
    assert heard == [(0, 1), *[(123, 1)] * 4, (0, 1)]


def test_only_readers_active_after_opening_start_recovery(game: Game) -> None:
    game.begin()
    game.lap(1)
    assert game.told() == [BACK]
    game.reopen(lambda: game.lap(0))
    assert game.told() == []
    beat = Ring.heartbeat

    def joins(ring: Ring, mute: bool) -> None:
        game.owners[0] = 2
        beat(ring, mute)

    with game.patch.context() as patch:
        patch.setattr(Ring, "heartbeat", joins)
        assert game.lap() == 1
    game.lap(0)
    assert game.told() == [BACK, LOST]
    game.lap(3)

    def last_block_before_open() -> None:
        game.lap(4)
        game.slots["batida"][0] += 1

    game.reopen(last_block_before_open)
    assert game.lap() == 1
    assert game.told() == []
    assert game.lap(5) == 1
    tone = fx.SendTestTone()
    send_test_tone(tone, game.posted.append)
    game.lap(0)
    game.lap()
    assert game.told() == [BACK, LOST, fx.ToneSent(tone, 0)]
    game.lap(6)
    game.lap(0)
    game.lap(7)
    game.reopen(game.lap, None)
    assert game.told() == [BACK, LOST, BACK, LOST]


def test_a_block_after_opening_counts_once_even_with_a_tone(game: Game) -> None:
    game.begin()
    game.reopen(lambda: game.lap(1), None)
    game.lap(0)
    assert game.told() == []
    game.reopen(lambda: game.lap(1))
    game.slots["batida"][1:] += 1
    game.lap()
    assert game.told() == []
    count, queued = list[int](), Ring.queued

    def a_tone_after_the_count(ring: Ring) -> int:
        game.owners[2] = 2
        count.append(len(ring.readers()))
        game.owners[2] = 0
        return queued(ring)

    game.patch.setattr(Ring, "queued", a_tone_after_the_count)
    game.slots["batida"][0] += 1
    game.lap()
    assert count and set(count) == {1}
    assert game.told() == [BACK]


def test_a_move_tells_only_the_loss_on_the_new_mic(game: Game) -> None:
    guard = MagicMock()
    game.patch.setattr(start, "_mapping", guard, raising=False)
    game.begin(0)
    game.slots["ep"][0] = 0
    game.lap(1, 1)
    assert game.closed == 0 and game.told() == []
    game.slots["ep"][0] = 123
    game.reopen(game.lap, 1)
    game.slots["batida"][2:] += 1
    game.lap()
    assert game.told() == []
    game.lap(1, 1, 2)
    assert game.told() == [BACK]
    game.lap(1, 0, 0)
    assert game.told() == [LOST]
    game.lap(1, 1)
    assert game.told() == [BACK]
    game.reopen(game.lap, 789)
    game.lap()
    assert game.told() == []
    game.stop()
    assert guard.__enter__.call_count == 3 and game.sounds[0].snapshot is None


def test_an_effect_retries_and_monitoring_survives_a_move(game: Game) -> None:
    ring, echo = game.record, fx.SendVoicePreset(b"echo", b"")
    ring["voz_taxa"] = RATE
    game.begin()

    def effect_is_asked() -> None:
        game.lap()
        send_voice_preset(echo, game.posted.append)
        game.lap()
        game.lap()
        if ring["alvo"][0] == 123:
            ring["preset_feito"] = ring["preset_seq"]
        game.lap()
        game.sounds[0].pump()

    effect_is_asked()
    assert fx.VoicePresetTaken(echo, 0, "none") in game.posted
    for target in [0, 123, 123]:
        game.reopen(effect_is_asked, target)
        game.posted.clear()
        for _ in range(8):
            game.opened.device.from_mic(np.ones((BLOCK, 1), np.float32))
            game.lap()
        game.sounds[0].pump()
        assert (now := meter()) is not None and now.mic > 0.5
        assert fx.MicRateChanged(RATE) in game.posted
    game.posted.clear()
    ring["preset_seq"] = ring["preset_feito"] = 0xFFFFFFFC
    send_voice_preset(echo, game.posted.append)
    game.lap()
    asked = list[int]()
    for ms in (0, 49, 1, *[50] * 19):
        game.slots["batida"] += ms
        game.lap()
        asked.append(int(ring["preset_seq"][0]))
    assert asked == [0xFFFFFFFE, 0xFFFFFFFE, *range(2, 39, 2), 38]
    assert ring["preset"][0][: ring["preset_n"][0]].tobytes() == b"echo"
    ring["preset_feito"] = ring["preset_seq"]
    game.lap()
    game.sounds[0].pump()
    assert fx.VoicePresetTaken(echo, 0, "none") in game.posted
