from ritmelli.audio.effects import (
    SetAutoLevel,
    SetMonitor,
    SetMonitorGain,
    SetMusicGain,
    SetVoiceMonitor,
    SetVoiceMonitorGain,
)
from ritmelli.features.mix.state import MixState, SoundStarted
from ritmelli.features.voice.state import VoiceState
from ritmelli.kernel import Outcome, Result, State, on


@on(SoundStarted)
def sound_started(state: State, _event: SoundStarted, /) -> Outcome[Result]:
    mix, voice = state[MixState], state[VoiceState]
    levels = (
        SetMusicGain(mix.volume),
        SetMonitor(mix.monitor),
        SetMonitorGain(mix.monitor_volume),
        SetAutoLevel(mix.auto_level),
        SetVoiceMonitor(voice.monitor),
        SetVoiceMonitorGain(voice.monitor_volume),
    )
    return Outcome(state, effects=levels)
