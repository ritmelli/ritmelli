from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from ritmelli.audio import effects as fx
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.run import meter, mute_voice, send_voice_preset
from ritmelli.ports.sound_device import effects, start
from ritmelli.ports.sound_device.reopen_ring_test import BACK, LOST, Game
from ritmelli.ports.sound_device.reopen_ring_test import game as game
from ritmelli.ports.sound_device.start_test import layout as layout
from ritmelli.ports.sound_device.tuning import PRESET_AGAIN_MS, PRESET_ASKS
from ritmelli.ports.sound_device.wasapi_test import REFUSED

ECHO = fx.SendVoicePreset(b"echo", b"app")
OFF = fx.SendVoicePreset(b"", b"")


def test_an_effect_retries_and_mic_input_survives_a_move(game: Game) -> None:
    ring, echo = game.record, ECHO
    ring["voz_taxa"] = RATE
    assert game.told(1) == [fx.MicRateChanged(RATE), BACK]
    failed = effects.DevicesFailed(game.request, REFUSED)
    for _ in range(2):
        assert game.reopen(game.lap, None) == [failed]
    send_voice_preset(echo, game.posted.append)
    game.slots["lido"][0] = ring["escrito"][0]
    assert game.lap() == game.lap() == 1
    ring["preset_feito"] = ring["preset_seq"]
    assert game.told(0) == [fx.VoicePresetTaken(echo, 0, "none"), LOST]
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
    game.slots["batida"] += 2000
    assert game.told(0) == [] and ring["sem_voz"][0] == 1


def test_a_new_choice_stops_retries_before_the_mixer_can_render(game: Game) -> None:
    ring = game.record[0]
    send_voice_preset(ECHO, game.posted.append)
    assert game.lap(1) == 1 and game.told(1, 0, 2) == [BACK]
    send_voice_preset(OFF, game.posted.append)
    for ms in (0, 50, 50, 50):
        game.slots["batida"] += ms
        assert game.lap() == 2 and ring["preset_seq"] == 2
    assert game.told(0, 0, 0) == [LOST] and game.told(0) == []
    assert (ring["preset_seq"], ring["preset_n"]) == (4, 0)
    ring["preset_feito"] = 4
    assert game.told(0) == [fx.VoicePresetTaken(OFF, 0, "none")]


@pytest.mark.parametrize("paused", [True, False])
def test_an_unanswered_effect_cannot_reach_a_late_reader(
    game: Game, paused: bool
) -> None:
    ring = game.record[0]
    for _ in range(2):
        assert game.refuse("devices.choose_headphones") == []
    if paused:
        assert game.told(1, 0, 2) == [BACK]
    send_voice_preset(ECHO, game.posted.append)
    mute_voice(fx.MuteVoice(on=True), game.posted.append)
    game.lap()
    game.lap()
    game.slots["batida"] += 1999
    assert game.told(int(paused)) == []
    last = int(ring["preset_seq"])
    assert (last, ring["preset_n"]) == ((0, 0) if paused else (4, len(ECHO.data)))
    game.slots["batida"] += 1
    refused = fx.VoicePresetTaken(ECHO, fx.NO_FILTER, "none")
    assert game.told(int(paused)) == [refused]
    assert (ring["preset_seq"], ring["preset_n"]) == (last + 2, 0)
    game.slots["batida"] += 50
    assert game.told(int(paused)) == [] and ring["preset_seq"] == last + 2
    game.slots["batida"] += 9000
    ring["preset_feito"] = ring["preset_seq"]
    assert game.told(0, 0, 0) == ([LOST] if paused else []) and game.told(1) == [BACK]
    assert (ring["preset_n"], ring["sem_voz"]) == (0, 1)
    assert game.closed == 0


def test_a_new_choice_has_its_own_deadline(game: Game) -> None:
    ring = game.record[0]
    send_voice_preset(ECHO, game.posted.append)
    game.lap()
    game.slots["batida"] += 1999
    next_effect = fx.SendVoicePreset(b"new", b"other")
    send_voice_preset(next_effect, game.posted.append)
    game.lap()
    game.slots["batida"] += 1
    assert game.told(0) == [] and ring["preset_seq"] == 2
    assert ring["preset"][: ring["preset_n"]].tobytes() == b"new"
    ring["preset_feito"] = 2
    assert game.told(0) == [fx.VoicePresetTaken(next_effect, 0, "none")]


def test_an_effect_answered_without_a_ring_does_not_expire_on_mapping(
    monkeypatch: pytest.MonkeyPatch, layout: Path, request: pytest.FixtureRequest
) -> None:
    with patch.object(start, "open_mapped", return_value=None):
        unmapped = Game(monkeypatch, layout, False)
        request.addfinalizer(unmapped.stop)
        assert isinstance(unmapped.reopen(unmapped.lap)[0], effects.DevicesOpened)
        send_voice_preset(ECHO, unmapped.posted.append)
        unmapped.lap()
        assert unmapped.told(0) == [fx.VoicePresetTaken(ECHO, fx.NO_FILTER, "chain")]
    unmapped.slots["batida"] += 2000
    for _ in range(110):
        unmapped.lap()
    assert unmapped.told() == [] and unmapped.record["preset_n"][0] == len(ECHO.data)
