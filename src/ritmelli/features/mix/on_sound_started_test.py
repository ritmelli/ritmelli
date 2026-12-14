import pytest

from ritmelli.audio.effects import (
    SetAutoLevel,
    SetMonitor,
    SetMonitorGain,
    SetMusicGain,
    SetVoiceMonitor,
    SetVoiceMonitorGain,
)
from ritmelli.features.mix.on_sound_started import sound_started
from ritmelli.features.mix.state import MixState, SoundStarted
from ritmelli.features.voice.state import VoiceState
from ritmelli.kernel import Outcome, State

SAVED = (
    State().put(MixState(0.3, 0.2, False, False)).put(VoiceState(0.9, False, True, 0.5))
)


@pytest.mark.parametrize(
    ("start", "levels"),
    [
        (State(), (0.6, True, 0.6, True, False, 0.8)),
        (SAVED, (0.3, False, 0.2, False, True, 0.5)),
        (State().put(MixState(monitor=False)), (0.6, False, 0.6, True, False, 0.8)),
    ],
)
def test_the_started_sound_gets_the_start_levels_and_no_voice_effect_and_saves_nothing(
    start: State, levels: tuple[float, bool, float, bool, bool, float]
) -> None:
    music, monitor, monitor_level, auto, voice, voice_level = levels
    assert sound_started(start, SoundStarted()) == Outcome(
        start,
        effects=(
            SetMusicGain(music),
            SetMonitor(monitor),
            SetMonitorGain(monitor_level),
            SetAutoLevel(auto),
            SetVoiceMonitor(voice),
            SetVoiceMonitorGain(voice_level),
        ),
    )
