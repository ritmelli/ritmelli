import numpy as np

from ritmelli.audio.core.mixer_test import Parts
from ritmelli.audio.messages import BLOCK, CutVoice, DuckGame, MonitorVoice, MusicGain


def test_live_reaches_only_the_game_even_with_music_and_microphone_off() -> None:
    parts = Parts(
        MusicGain(0), CutVoice(True), MonitorVoice(True, 1), DuckGame(12, BLOCK)
    )
    voice = np.full(BLOCK, 0.25, np.float32)
    live = np.linspace(-1, 1, BLOCK, dtype=np.float32)
    parts.mixer.voice(voice, True, True)
    parts.mixer.live(live)
    game, phones = parts.mixer.render()
    np.testing.assert_array_equal(game, np.column_stack((live, live)))
    assert phones is not None and (phones == 0.25).all()


def test_live_adds_to_the_microphone_before_clipping_for_one_block() -> None:
    mixer = Parts(MusicGain(0.5)).mixer
    voice = np.linspace(-0.75, 0.75, BLOCK, dtype=np.float32)
    mixer.voice(voice, True, True)
    baseline = np.column_stack((voice, voice))
    np.testing.assert_array_equal(mixer.render().game, baseline)
    mixer.live(voice)
    np.testing.assert_array_equal(mixer.render().game, np.clip(2 * baseline, -1, 1))
    np.testing.assert_array_equal(mixer.render().game, baseline)
