from ritmelli.features.voice.on_voice_sound_started import voice_sound_started
from ritmelli.features.voice.state import VoiceSoundStarted
from ritmelli.features.voice.voice_effect_test import EMPTY
from ritmelli.kernel import Outcome, State


def test_the_started_sound_clears_the_voice_preset() -> None:
    idle = State()
    assert voice_sound_started(idle, VoiceSoundStarted()) == Outcome(
        idle, effects=(EMPTY,)
    )
