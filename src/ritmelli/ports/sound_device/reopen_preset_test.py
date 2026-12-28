import numpy as np
import pytest

from ritmelli.audio import effects as fx
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.run import meter, mute_voice, send_voice_preset
from ritmelli.audio.tuning import RING_RETRY_S
from ritmelli.ports.sound_device import effects, tuning
from ritmelli.ports.sound_device.reopen_ring_test import BACK, LOST, Game
from ritmelli.ports.sound_device.reopen_ring_test import game as game
from ritmelli.ports.sound_device.start_test import layout as layout

ECHO = fx.SendVoicePreset(b"echo", b"app")
WAIT = int(tuning.PRESET_WAIT_MS)


def test_an_effect_retries_and_mic_input_survives_a_move(game: Game) -> None:
    ring, echo = game.record[0], ECHO
    ring["voz_taxa"] = RATE
    assert game.told(1) == [fx.MicRateChanged(RATE), BACK]
    for _ in range(2):
        assert game.refuse("devices.choose_headphones", game.lap) == []
    send_voice_preset(echo, game.posted.append)
    game.slots["lido"][0] = ring["escrito"]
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
    gap, window = int(tuning.PRESET_AGAIN_MS), game.layout.constants["MICFX_APP_MS"]
    for ms in (0, gap - 1, 1, *[gap] * (window // gap - 1)):
        game.slots["batida"] += ms
        game.lap()
        asked.append(int(ring["preset_seq"]))
    last = 2 * (int(tuning.PRESET_ASKS) - 1)
    assert asked == [0xFFFFFFFE, 0xFFFFFFFE, *range(2, last + 1, 2), last]
    assert ring["preset"][: ring["preset_n"]].tobytes() == echo.data
    ring["preset_feito"] = asked[0]
    assert game.told(0) == [] and ring["sem_voz"] == 0
    ring["preset_erro"], ring["preset_feito"] = 3, ring["preset_seq"]
    assert game.told(0) == [fx.VoicePresetTaken(echo, 3, "chain")]
    assert ring["sem_voz"] == 1
    game.slots["batida"] += WAIT
    assert game.told(0) == [] and ring["sem_voz"] == 1


@pytest.mark.parametrize("paused", [True, False])
def test_a_late_reader_cannot_take_an_expired_effect(game: Game, paused: bool) -> None:
    ring = game.record[0]
    for _ in range(2):
        assert game.refuse("devices.choose_headphones") == []
    if paused:
        assert game.told(1, 0, 2) == [BACK]
    send_voice_preset(ECHO, game.posted.append)
    mute_voice(fx.MuteVoice(on=True), game.posted.append)
    assert game.lap() == game.lap() == (2 if paused else 0)
    game.slots["batida"] += WAIT - 1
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
    assert (ring["preset_n"], ring["sem_voz"], game.closed) == (0, 1, 0)


@pytest.mark.parametrize("game", ["unmapped"], indirect=True)
@pytest.mark.parametrize("when", ["pending", "answered", "replaced"])
def test_mapping_keeps_the_current_deadline(game: Game, when: str) -> None:
    ring = game.record[0]
    initial = fx.SendVoicePreset(b"", b"app") if when == "replaced" else ECHO
    send_voice_preset(initial, game.posted.append)
    assert isinstance(game.reopen(game.lap)[0], effects.DevicesOpened)
    if when != "pending":
        assert game.told(0) == [fx.VoicePresetTaken(initial, fx.NO_FILTER, "chain")]
    game.slots["batida"] += int(RING_RETRY_S * 1000)
    if when == "replaced":
        send_voice_preset(ECHO, game.posted.append)
    game.sounds[0].lap(RING_RETRY_S)
    if when == "replaced":
        assert (ring["preset_seq"], ring["sem_voz"]) == (0, 0)
        game.slots["batida"] += WAIT - 1
        newer = fx.SendVoicePreset(b"new", b"other")
        send_voice_preset(newer, game.posted.append)
        game.lap()
        game.slots["batida"] += 1
        assert game.told(0) == [] and ring["preset_seq"] == 2
        assert ring["preset"][: ring["preset_n"]].tobytes() == newer.data
        ring["preset_feito"] = 2
        assert game.told(0) == [fx.VoicePresetTaken(newer, 0, "none")]
        return
    assert game.told() == [] and ring["preset_n"] == len(ECHO.data)
    game.slots["batida"] += int(RING_RETRY_S * 1000)
    answered = when == "answered"
    refused = fx.VoicePresetTaken(ECHO, fx.NO_FILTER, "none")
    assert game.told(0) == ([] if answered else [refused])
    assert ring["preset_n"] == (len(ECHO.data) if answered else 0)
    if not answered:
        ring["preset_feito"] = ring["preset_seq"]
        assert game.told(1) == [BACK]
