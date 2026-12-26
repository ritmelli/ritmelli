import numpy as np

from ritmelli.audio.core.mixer import Decoded
from ritmelli.audio.core.mixer_test import Parts
from ritmelli.audio.messages import (
    BLOCK,
    CutVoice,
    DuckGame,
    Load,
    MusicGain,
    QuickSoundDone,
    QuickSoundPlay,
    QuickSoundsQuiet,
    Started,
    Tone,
)


def sound(frames: int) -> Decoded:
    return Decoded(np.full((frames, 2), 0.5, np.float32))


def test_a_quick_sound_plays_over_the_music_once_ready_then_is_done() -> None:
    parts = Parts(MusicGain(1.0), Load(1, 0, 1, 0.0), QuickSoundPlay(7, 3))
    parts.inbox.append(QuickSoundPlay(8, 4))
    parts.slots.update({3: Decoded(None), 4: sound(0)})
    parts.mixer.render()
    parts.put(0.25, 0.25, 0.25, 0.25)
    heard = [float(parts.mixer.render().game[-1, 0])]
    parts.slots[3].audio = sound(720).audio
    heard.append(float(parts.mixer.render().game[479, 0]))
    game = parts.mixer.render().game
    heard += [float(game[239, 0]), float(game[240, 0])]
    parts.mixer.render()
    assert heard == [0.25, 0.75, 0.75, 0.25]
    started = Started(1, BLOCK, 0.0)
    done = [QuickSoundDone(8, 4, True), started, QuickSoundDone(7, 3, True)]
    assert list(parts.outbox) == done


def test_a_duck_ramps_down_in_a_block_and_back_at_its_frame_with_no_event() -> None:
    parts = Parts(Load(1, 0, 1, 0.0))
    parts.mixer.render()
    parts.put(1.0, 1.0, 1.0, 1.0)
    parts.mixer.render()
    parts.put(1.0)
    parts.inbox.extend([MusicGain(1.0), DuckGame(20.0, 2 * BLOCK)])
    heard = list[tuple[float, float, float]]()
    for _ in range(4):
        game = parts.mixer.render().game
        heard.append((float(game[0, 0]), float(game[-1, 0]), parts.levels.now["track"]))
    ducked = [(1.0, 0.1, 0.1), (0.1, 0.1, 0.1), (0.1, 1.0, 1.0), (1.0, 1.0, 1.0)]
    assert np.allclose(heard, ducked)
    assert list(parts.outbox) == [Started(1, BLOCK, 0.0)]


def test_quiet_stops_every_quick_sound_and_one_not_ready_never_plays() -> None:
    parts = Parts(MusicGain(1.0), QuickSoundPlay(1, 1), QuickSoundPlay(2, 2))
    parts.slots.update({1: sound(4 * BLOCK), 2: Decoded(None)})
    heard = [float(parts.mixer.render().game[0, 0])]
    parts.inbox.append(QuickSoundsQuiet())
    heard.append(float(parts.mixer.render().game.max()))
    parts.slots[2].audio = sound(BLOCK).audio
    heard.append(float(parts.mixer.render().game.max()))
    assert heard == [0.5, 0.0, 0.0]
    done = [QuickSoundDone(1, 1, False), QuickSoundDone(2, 2, False)]
    assert list(parts.outbox) == done


def test_the_tone_never_plays_with_the_voice_cut_nor_its_rest_after() -> None:
    parts = Parts(CutVoice(True), Tone(1))
    blocks = [parts.mixer.render().game.copy()]
    for on in (False, None, False, True, False, None):
        parts.inbox.append(Tone(1) if on is None else CutVoice(on))
        blocks.append(parts.mixer.render().game.copy())
    sounded = [bool(block.any()) for block in blocks]
    assert sounded == [False, False, True, True, False, False, True]
    assert (blocks[2] == blocks[6]).all()


def test_the_tone_adds_to_the_music_in_float32_as_v0_7_0() -> None:
    alone = Parts(Tone(1))
    under = Parts(MusicGain(1.0), QuickSoundPlay(1, 1), Tone(1))
    under.slots[1] = sound(BLOCK)
    assert (under.mixer.render().game == 0.5 + alone.mixer.render().game).all()
