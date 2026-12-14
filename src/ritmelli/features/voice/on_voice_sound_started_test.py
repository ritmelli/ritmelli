from ritmelli.audio.effects import SendVoicePreset
from ritmelli.features.voice.on_voice_sound_started import voice_sound_started
from ritmelli.features.voice.state import VoiceSoundStarted, VoiceState
from ritmelli.kernel import Outcome, State


def test_the_started_sound_clears_the_voice_preset_unless_one_is_already_asked() -> (
    None
):
    idle = State()
    asking = State().put(VoiceState(asked="eco"))
    assert voice_sound_started(idle, VoiceSoundStarted()) == Outcome(
        idle, effects=(SendVoicePreset(b"", b"", lane="voice.preset"),)
    )
    assert voice_sound_started(asking, VoiceSoundStarted()) == Outcome(asking)
