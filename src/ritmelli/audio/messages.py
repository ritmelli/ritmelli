"""What crosses into the sound thread and out of it, and how. Seven ways:

1. Keeper to sound: commands, ready and serializable data, in a queue with no lock,
   with the keeper as its one producer. For the session, the mute and the shared voice
   hold at once, without the queue: each lap reads them in `Lap.sharing`, which the
   keeper replaces whole. A mute cuts the voice in the game at once too. It also goes
   in the queue, which waits for the next block, and a filter that stalls holds it
   back: the game gets the voice back only once the mixer takes the unmute.
2. Sound to keeper: events, in a queue with no lock that the pump empties 15 times a
   second. The sound thread never wakes another thread.
3. Sound to screens: the meter, a last value that may be lost. It is not state.
4. Feeder to sound: decoded audio, copied into blocks the deck allocated once and kept
   by their number. The feeder never hands over an array of its own to play. A bend
   of blocks already on the deck goes in one offer, and the sound thread copies it
   over those blocks, and drops the blocks after it, before it takes the first.
5. Sound to headphones: a short queue that the thread of the device takes from.
6. Fallback microphone to sound: the voice, pushed by the thread of the device when the
   microphone has no filter.
7. The open input stream: nothing is read from it while the filter lives. It keeps the
   filter and the ring alive with the game closed; closing it takes the ring down.
"""

from dataclasses import dataclass, field
from typing import Any, Literal

RATE = 48000
BLOCK = 480
CHANNELS = 2

ByApp = Literal["chain", "missing", "none"]


@dataclass(frozen=True)
class AudioCommand:
    pass


@dataclass(frozen=True)
class AudioEvent:
    pass


@dataclass(frozen=True)
class Load(AudioCommand):
    token: int
    deck: int
    generation: int
    seconds: float
    paused: bool = False


@dataclass(frozen=True)
class Unload(AudioCommand):
    token: int
    deck: int


@dataclass(frozen=True)
class MusicGain(AudioCommand):
    level: float


@dataclass(frozen=True)
class Started(AudioEvent):
    token: int
    frame: int
    seconds: float


@dataclass(frozen=True)
class Ended(AudioEvent):
    token: int
    frame: int
    seconds: float


@dataclass(frozen=True)
class Failed(AudioEvent):
    token: int
    reason: str


@dataclass(frozen=True)
class DryOut(AudioEvent):
    at: float
    lap_ms: float
    state: str
    readers: int
    level_db: float


@dataclass(frozen=True)
class ReadersChanged(AudioEvent):
    count: int


@dataclass(frozen=True)
class RingFailed(AudioEvent):
    reason: str
    fault: dict[str, Any] = field(compare=False)


@dataclass(frozen=True)
class MonitorMusic(AudioCommand):
    on: bool
    level: float


@dataclass(frozen=True)
class MonitorVoice(AudioCommand):
    on: bool
    level: float


@dataclass(frozen=True)
class CutVoice(AudioCommand):
    on: bool


@dataclass(frozen=True)
class ShareVoice(AudioCommand):
    on: bool


@dataclass(frozen=True)
class MicRate(AudioEvent):
    hz: int


@dataclass(frozen=True)
class Hold(AudioCommand):
    token: int
    deck: int


@dataclass(frozen=True)
class Continue(AudioCommand):
    token: int
    deck: int


@dataclass(frozen=True)
class Jump(AudioCommand):
    token: int
    deck: int
    generation: int
    seconds: float


@dataclass(frozen=True)
class Held(AudioEvent):
    token: int
    frame: int
    seconds: float


@dataclass(frozen=True)
class Continued(AudioEvent):
    token: int
    frame: int
    seconds: float


@dataclass(frozen=True)
class Moved(AudioEvent):
    token: int
    frame: int
    seconds: float


@dataclass(frozen=True)
class Starved(AudioEvent):
    token: int
    frame: int


@dataclass(frozen=True)
class Fed(AudioEvent):
    token: int


@dataclass(frozen=True)
class Measured(AudioEvent):
    token: int
    lufs: float
    whole: bool


@dataclass(frozen=True)
class Loop(AudioCommand):
    on: bool


@dataclass(frozen=True)
class Preset(AudioCommand):
    token: int
    data: bytes
    app: bytes


@dataclass(frozen=True)
class PresetTaken(AudioEvent):
    token: int
    error: int
    by_app: ByApp


@dataclass(frozen=True)
class ChainFailed(AudioEvent):
    pass


@dataclass(frozen=True)
class Released(AudioEvent):
    stream: str


@dataclass(frozen=True)
class AutoGain(AudioCommand):
    on: bool


@dataclass(frozen=True)
class DeckGain(AudioCommand):
    deck: int
    db: float


@dataclass(frozen=True)
class QuickSoundPlay(AudioCommand):
    token: int
    slot: int


@dataclass(frozen=True)
class QuickSoundsQuiet(AudioCommand):
    pass


@dataclass(frozen=True)
class QuickSoundDone(AudioEvent):
    token: int
    slot: int
    ended: bool


@dataclass(frozen=True)
class DuckGame(AudioCommand):
    db: float
    frames: int


@dataclass(frozen=True)
class Tone(AudioCommand):
    token: int


@dataclass(frozen=True)
class ToneTaken(AudioEvent):
    token: int
    readers: int


@dataclass(frozen=True)
class NotifyAt(AudioCommand):
    token: int
    deck: int
    seconds: float


@dataclass(frozen=True)
class ReachedMark(AudioEvent):
    token: int
    frame: int


@dataclass(frozen=True)
class StartTransition(AudioCommand):
    token: int
    out_deck: int
    in_deck: int
    in_token: int
    in_generation: int
    in_from_block: int
    in_seconds: float
    in_db: float
    at_block: int
    latest_block: int
    splice_generation: int


@dataclass(frozen=True)
class HandedOver(AudioEvent):
    token: int
    frame: int
    seconds: float
    out_seconds: float


@dataclass(frozen=True)
class SpliceDone(AudioEvent):
    token: int
    frame: int
    seconds: float
    whole: bool


@dataclass(frozen=True)
class TransitionLate(AudioEvent):
    token: int


@dataclass(frozen=True)
class CancelTransition(AudioCommand):
    token: int
