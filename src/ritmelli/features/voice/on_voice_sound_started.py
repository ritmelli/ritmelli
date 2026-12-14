from ritmelli.audio.effects import SendVoicePreset
from ritmelli.features.voice.state import VoiceSoundStarted, VoiceState
from ritmelli.kernel import Outcome, Result, State, on


@on(VoiceSoundStarted)
def voice_sound_started(state: State, _event: VoiceSoundStarted, /) -> Outcome[Result]:
    if state[VoiceState].asked is not None:
        return Outcome(state)
    sent = SendVoicePreset(b"", b"", lane="voice.preset")
    return Outcome(state, effects=(sent,))
