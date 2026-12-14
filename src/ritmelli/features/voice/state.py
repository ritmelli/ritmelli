from dataclasses import dataclass
from typing import Literal

from ritmelli.kernel import Event, Message, Role, shown, slice_


@dataclass(frozen=True)
class EffectLook:
    color: str
    ink: str
    label: str
    font: Literal["normal", "narrow", "wide", "italic"]
    finish: Literal["plain", "hammered"]
    icon: str
    enamel: str


@dataclass(frozen=True)
class VoiceEffectOption:
    id: str
    name: str
    group: str
    look: EffectLook | None = None
    latency_ms: float = 0.0


@dataclass(frozen=True)
class Pedal:
    voices: tuple[str, ...]
    step: Literal["say", "listening", "ready"] | None = None
    progress: float | None = None
    error: Message | None = None


@slice_
@dataclass(frozen=True)
class VoiceState:
    mic_volume: float = shown(1.0, to={Role.PHONE})
    muted: bool = shown(False, to={Role.PHONE})
    monitor: bool = shown(False, to={Role.PHONE})
    monitor_volume: float = shown(0.8, to={Role.PHONE})
    effect: str = shown("none", to={Role.PHONE})
    effects: tuple[VoiceEffectOption, ...] = shown((), to={Role.PHONE})
    pedal: Pedal | None = shown(None, to={Role.PHONE})
    pedal_voice: str | None = shown(None, to={Role.PHONE})
    speaker_hz: float | None = None
    rate: int = 48000
    asked: str | None = None
    used: str = ""


@dataclass(frozen=True)
class VoiceSoundStarted(Event, feature="voice"): ...
