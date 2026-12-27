import numpy as np

from ritmelli.audio.core.mixer_test import Parts
from ritmelli.audio.messages import (
    BLOCK,
    DuckGame,
    Load,
    MonitorMusic,
    MonitorVoice,
    MusicGain,
)


def test_the_music_reaches_the_headphones_at_its_level_with_the_game_at_0() -> None:
    parts = Parts(Load(1, 0, 1, 0.0))
    parts.mixer.render()
    loud = np.tile(np.array([4.0, -4.0], np.float32), (BLOCK, 1))
    assert parts.deck.put(1, loud) and parts.deck.put(1, loud)
    parts.inbox.append(MonitorMusic(True, 0.5))
    parts.mixer.render()
    game, headphones = parts.mixer.render()
    assert headphones is not None
    assert (headphones == [1.0, -1.0]).all()
    assert not game.any()
    assert parts.levels.now["track"] == 2.0
    parts.inbox.append(MonitorMusic(False, 0.5))
    assert parts.mixer.render().headphones is None


def test_one_s_own_voice_reaches_the_headphones_at_its_level() -> None:
    parts = Parts(MonitorVoice(True, 0.5))
    parts.mixer.voice(np.full(BLOCK, 0.5, np.float32), False, True)
    headphones = parts.mixer.render().headphones
    assert headphones is not None
    assert (headphones == 0.25).all()
    assert parts.levels.now["mic"] == 0.5
    parts.inbox.append(MonitorVoice(False, 0.5))
    assert parts.mixer.render().headphones is None


def test_a_duck_lowers_the_music_in_the_headphones_and_not_one_s_voice() -> None:
    parts = Parts(MusicGain(0.25), MonitorMusic(True, 0.5), Load(1, 0, 1, 0.0))
    parts.mixer.render()
    parts.play(0.5)
    parts.inbox.append(DuckGame(6.0, BLOCK))
    voice = np.full(BLOCK, 0.25, np.float32)
    heard = list[tuple[float, float]]()
    for block in range(32):
        parts.put(0.5)
        parts.inbox.append(MonitorVoice(block % 2 == 1, 0.75))
        parts.mixer.voice(voice if block % 4 < 2 else None, False, True)
        game, headphones = parts.mixer.render()
        assert headphones is not None
        own = 0.75 * 0.25 * (block % 4 == 1)
        assert np.allclose(headphones - own, 2 * game, rtol=0, atol=1e-6)
        heard.append((float(game[-1, 0]), parts.levels.now["track"]))
    ends = [10 ** (min(0.2 * block - 6, 0) / 20) for block in range(32)]
    assert np.allclose(heard, [(0.125 * end, 0.25 * end) for end in ends])


def test_one_s_own_voice_reaches_the_game_only_when_the_lap_asks() -> None:
    parts = Parts()
    voice = np.full(BLOCK, 0.5, np.float32)
    parts.mixer.voice(voice, True, True)
    asked = parts.mixer.render().game.copy()
    parts.mixer.voice(voice, False, True)
    assert (asked == 0.5).all()
    assert not parts.mixer.render().game.any()


def test_a_voice_kept_out_of_the_headphones_still_reaches_the_game() -> None:
    parts = Parts(MonitorVoice(True, 0.5))
    parts.mixer.voice(np.full(BLOCK, 0.5, np.float32), True, False)
    game, headphones = parts.mixer.render()
    assert (game == 0.5).all()
    assert headphones is not None and not headphones.any()
    assert parts.levels.now["mic"] == 0.0
