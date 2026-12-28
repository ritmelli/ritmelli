from collections.abc import Callable, Iterator
from pathlib import Path
from unittest.mock import create_autospec, patch

import numpy as np
import pytest

from ritmelli.audio import effects as fx
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.ring import Ring
from ritmelli.audio.ring_test import NOW
from ritmelli.audio.run import meter, mute_voice, send_test_tone, send_voice_preset
from ritmelli.kernel import Event
from ritmelli.ports.sound_device import run, start
from ritmelli.ports.sound_device.effects import DevicesFailed, OpenDevices
from ritmelli.ports.sound_device.start_test import FFMPEG, UMC, Mapping, Pc, voiced
from ritmelli.ports.sound_device.start_test import layout as layout
from ritmelli.ports.sound_device.tuning import PRESET_AGAIN_MS, PRESET_ASKS

REFUSED = "Error opening OutputStream: Device unavailable"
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
    request = OpenDevices(UMC, None)

    def __init__(self, patch: pytest.MonkeyPatch, layout: Path) -> None:
        super().__init__(layout, 0)
        self.posted = list[Event]()
        self.slots = self.record["leitor"][0]
        self.slots["batida"], self.slots["ep"][:2] = NOW, (123, 1)
        self.owners = self.slots["dono"]
        self.opened = voiced(lambda: None)
        self.pc = Pc(patch, self, self.opened, 123)
        self.setup = start.SoundSetup(UMC, None, FFMPEG, layout, None, None, None)
        self.sounds = list[Steps]()
        self.stop: Callable[[], None] = lambda: None
        patch.setattr(start, "tick_ms", lambda: int(self.slots["batida"].max()))
        patch.setattr(start, "Sound", Steps)
        patch.setattr(start, "voice_dll", lambda: None)
        record = create_autospec(Steps.start, side_effect=self.sounds.append)
        patch.setattr(Steps, "start", record)

    def close(self) -> None:
        assert self.sounds[0].mapping.locked()
        super().close()

    def begin(self, target: int = 123) -> None:
        self.pc.target_of_mic.side_effect = [target]
        self.stop = start.start(self.posted.append, self.setup)
        self.posted.clear()
        self.lap()

    def lap(self, *reading: int) -> int:
        self.owners[: len(reading)] = reading
        return self.sounds[0].lap()

    def reopen(self, scan: Callable[[], object], mic: int | None = 123) -> list[Event]:
        def rescan(sd: object) -> None:
            scan()

        outcome = OSError(REFUSED) if mic is None else self.opened
        self.pc.open_devices.side_effect = [outcome]
        self.pc.target_of_mic.side_effect = [mic]
        replies = list[Event]()
        with patch.object(start, "rescan", rescan):
            run.open_devices(self.request, replies.append)
        return replies

    def told(self, *reading: int) -> list[Event]:
        if reading:
            self.lap(*reading)
        self.sounds[0].pump()
        told = self.posted.copy()
        self.posted.clear()
        return told


@pytest.fixture
def game(monkeypatch: pytest.MonkeyPatch, layout: Path) -> Iterator[Game]:
    made = Game(monkeypatch, layout)
    yield made
    made.stop()
    assert made.sounds[0].snapshot is None and made.closed == 1
    assert made.record["alvo"][0] == 0


@pytest.mark.parametrize("during", [False, True])
def test_muted_as_a_game_joins_before_or_during_a_try(game: Game, during: bool) -> None:
    game.pc.open_devices.side_effect = [OSError(REFUSED)]
    game.begin()
    mute_voice(fx.MuteVoice(on=True), game.posted.append)
    heard = list[tuple[int, int]]()

    def read() -> None:
        if during:
            game.lap()
        game.lap(1)
        heard.append((int(game.record["alvo"][0]), int(game.record["sem_voz"][0])))

    for target in (123, None, 0):
        assert game.lap(0) == 0
        game.owners[0] = not during
        game.reopen(read, target)
        read()
    assert heard == [(0, 1), *[(123, 1)] * 4, (0, 1)]


def test_only_readers_active_after_opening_start_recovery(game: Game) -> None:
    game.begin()

    def joins(*_: object) -> None:
        game.owners[0] = 2

    with patch.object(Ring, "heartbeat", joins):
        assert game.lap() == 1 and game.told() == [BACK]
    game.lap(0)
    game.reopen(game.lap)
    assert game.told() == []
    game.lap(3)

    def last_block_before_open() -> None:
        game.lap(4)
        game.slots["batida"][0] += 1

    game.reopen(last_block_before_open)

    def release(ring: Ring) -> list[int]:
        game.owners[0] = 0
        return [0]

    with patch.object(Ring, "_alive", release):
        assert game.lap() == 1
    assert game.told(0) == []
    assert game.lap(5) == 1
    tone = fx.SendTestTone()
    send_test_tone(tone, game.posted.append)
    game.lap(0)
    assert game.told(0) == [BACK, LOST, fx.ToneSent(tone, 0)]
    assert game.told(6) == [BACK]
    game.request = OpenDevices(UMC, None, lane="devices.reader_reopen")
    refused = [DevicesFailed(game.request, REFUSED)]
    assert game.reopen(game.lap, None) == refused
    assert game.told() == [LOST] and game.told(0) == []
    for reader, expected in ((0, []), (0, []), (7, [BACK, LOST]), (7, [])):
        assert game.told(reader) == []
        assert game.reopen(game.lap, None) == refused
        assert game.told() == expected
    assert game.told(0) == []


def test_a_block_after_opening_counts_once_even_with_a_tone(game: Game) -> None:
    game.begin()
    game.lap(2)
    game.reopen(game.lap, None)
    assert game.told() == [BACK, LOST]
    game.reopen(lambda: game.lap(1))
    game.slots["batida"][1:] += 1
    assert game.told(1) == []
    tone, queued = fx.SendTestTone(), Ring.queued

    def join(ring: Ring) -> int:
        game.slots["lido"][:] = game.record["escrito"][0]
        game.owners[2] = 2
        return queued(ring)

    game.slots["batida"][0] += 1
    send_test_tone(tone, game.posted.append)
    with patch.object(Ring, "queued", join):
        assert game.told(1) == [BACK, fx.ToneSent(tone, 1)]


def test_a_move_tells_only_the_loss_on_the_new_mic(game: Game) -> None:
    game.begin()
    sound, snapshot = game.sounds[0], game.sounds[0].snapshot
    assert snapshot is not None

    def checked() -> None:
        assert sound.mapping.locked()
        snapshot()

    sound.snapshot = checked
    assert game.told(1, 1) == [BACK]

    def switch(*_: object) -> None:
        game.reopen(lambda: None, 1)
        game.slots["batida"][0] += 10

    with patch.object(Ring, "heartbeat", switch):
        assert game.lap() == 1
    game.slots["batida"][2:] += 1
    assert game.told(1, 1) == []
    assert game.told(1, 1, 2) == [BACK]
    assert game.told(1, 0, 0) == [LOST]
    assert game.told(1, 1) == [BACK]
    sound.snapshot = pytest.fail
    game.reopen(game.lap, 0)
    game.slots["ep"][0] = 0
    assert game.told(1, 1) == [] and game.closed == 0


def test_an_effect_retries_and_monitoring_survives_a_move(game: Game) -> None:
    ring, echo = game.record, fx.SendVoicePreset(b"echo", b"")
    ring["voz_taxa"] = RATE
    game.begin()
    assert game.told(1) == [fx.MicRateChanged(RATE), BACK]
    for _ in range(2):
        game.reopen(game.lap, None)
    send_voice_preset(echo, game.posted.append)
    game.slots["lido"][0] = ring["escrito"][0]
    game.lap()
    game.lap()
    ring["preset_feito"] = ring["preset_seq"]
    assert game.told(0) == [fx.VoicePresetTaken(echo, 0, "none")]
    for target in (0, 123, 123):
        game.reopen(game.lap, target)
        for _ in range(8):
            game.opened.device.from_mic(np.ones((BLOCK, 1), np.float32))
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
    assert game.told(0) == [fx.VoicePresetTaken(echo, 3, "none")]
