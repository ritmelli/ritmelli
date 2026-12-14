from collections.abc import Callable
from dataclasses import replace

from ritmelli.features.voice.ops.options import options
from ritmelli.features.voice.state import (
    EffectLook,
    Pedal,
    VoiceEffectOption,
    VoiceState,
)
from ritmelli.kernel import Effect
from ritmelli.ports.voice_changer.effects import StartVoiceChanger, StopVoiceChanger

PEDAL = "voice-changer"
LANE = "voice.changer"
LOOK = EffectLook("#4B2245", "#EBCB7A", "VOX", "wide", "plain", PEDAL, "#582250")


def with_pedal(latency_ms: Callable[[], float], /) -> tuple[VoiceEffectOption, ...]:
    pedal = VoiceEffectOption(PEDAL, "Voice changer", "personagem", LOOK, latency_ms())
    return (*options(), pedal)


def switched(voice: VoiceState, effect_id: str, /) -> tuple[Effect, ...]:
    was = voice.effect if voice.asked is None else voice.asked
    match voice.pedal:
        case Pedal(voices=(first, *_)) if was != PEDAL and effect_id == PEDAL:
            chosen = voice.pedal_voice or first
            return (StartVoiceChanger(chosen, voice.speaker_hz, lane=LANE),)
        case Pedal() if was == PEDAL and effect_id != PEDAL:
            return (StopVoiceChanger(lane=LANE),)
        case _:
            return ()


def started(pedal: Pedal, speaker_hz: float | None, /) -> Pedal:
    step = "say" if speaker_hz is None else None
    return replace(pedal, step=step, progress=None, error=None)
