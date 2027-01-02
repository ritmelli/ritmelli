import math
from dataclasses import dataclass
from typing import Literal

from ritmelli.audio.growing import streaming
from ritmelli.audio.messages import ByApp
from ritmelli.kernel import Effect, Event

NO_FILTER = -1
NO_AUDIO = "the decoder gave no audio"
PREPARED = "prepared"


@dataclass(frozen=True)
class SetMusicGain(Effect):
    """The music plays at gain `level`, from 0 to 1."""

    level: float


@dataclass(frozen=True)
class LoadDeck(Effect):
    """The deck opens the stream and plays it from second `start`, repeat on or off.
    `lufs` is the loudness already measured for the track, or None. Each load brings
    its own. `tag` belongs to whoever asks, the ref the loudness and the stream
    waveform of the track are kept under: it comes back in `of`, and the feeder keeps
    them by it. `keep_waveform` also keeps the columns when a temporary download
    arrives as a complete file. With `paused`, the deck plays nothing until a
    ResumeDeck. With repeat off, a stream cut before `retry_before` ends with DeckEnded
    and no handover, for a retry, unless repeat already started it over from such a cut.
    So does a failed download, with repeat on too. After a SwapStream both hand over.
    With PREPARED as `stream`, the track of the last PrepareTransition plays with no
    plan, from what the sound holds of it on, with the `retry_before` it was prepared
    with, also once repeat started it over. DeckFailed says that it holds nothing."""

    stream: str
    start: float
    repeat: bool
    lufs: float | None
    tag: str | None = None
    keep_waveform: bool = False
    paused: bool = False
    retry_before: float = 0.0

    @property
    def streaming(self) -> bool:
        return streaming(self.stream)


@dataclass(frozen=True)
class DeckStarted(Event):
    """The deck began to play at `frame` of the sound, at second `seconds` of the
    track. A paused deck says it once its first block is there, and plays none of it."""

    of: LoadDeck
    frame: int
    seconds: float


@dataclass(frozen=True)
class DeckFailed(Event):
    """The LoadDeck in `of` played nothing, and `reason` says why."""

    of: LoadDeck
    reason: str


@dataclass(frozen=True)
class StopDeck(Effect):
    """The deck lets its track go and stays empty until the next LoadDeck."""


@dataclass(frozen=True)
class PauseDeck(Effect):
    """The deck stops at the next block. While it loads, it stops for real at its
    start second. On an empty deck, nothing stops."""


@dataclass(frozen=True)
class DeckPaused(Event):
    """The deck stopped at `frame` of the sound, at second `seconds` of the track:
    0.0 at once on an empty deck."""

    of: PauseDeck
    frame: int
    seconds: float


@dataclass(frozen=True)
class ResumeDeck(Effect):
    """The paused deck plays on from where it stopped, and the one paused while it
    loaded plays from its start second. On an empty deck, nothing plays."""


@dataclass(frozen=True)
class DeckResumed(Event):
    """The deck played on at `frame` of the sound, from second `seconds` of the
    track on air: the next one when the resume lands in the block of the handover."""

    of: ResumeDeck
    frame: int
    seconds: float


@dataclass(frozen=True)
class SeekDeck(Effect):
    """The track on the deck plays from `seconds`, cut at its end. Paused, it stays
    paused; ended, it plays again. On an empty deck, nothing plays."""

    seconds: float


@dataclass(frozen=True)
class DeckMoved(Event):
    """One per SeekDeck, at `frame` of the sound and second `seconds` of the track:
    0.0 at once on an empty deck. At the end or past it, or when the decoder fails,
    DeckEnded follows. A LoadDeck before the first block after the SeekDeck still
    lets it out, before the DeckStarted of that load."""

    of: SeekDeck
    frame: int
    seconds: float


@dataclass(frozen=True)
class ReadPosition(Effect):
    """`tag` belongs to whoever asks, the ref of the track it means to measure: it
    comes back in `of`, and the sound does not read it."""

    tag: str


@dataclass(frozen=True)
class PositionRead(Event):
    """The second of the track on the deck when the sound read it: 0.0 on an empty
    deck."""

    of: ReadPosition
    seconds: float


@dataclass(frozen=True)
class RepeatDeck(Effect):
    """On, the track on the deck plays again from 0 at each end that comes, with no
    gap, as the sound thread decides. Turned on at the end, it plays nothing: send
    SeekDeck(0.0) too."""

    on: bool


@dataclass(frozen=True)
class AdoptDeck(Effect):
    """After a handover, the track that came on air takes the place of the load the
    sound holds for the deck, and gives no DeckStarted or DeckFailed. `tag` belongs
    to whoever asks: it comes back in `of`, and the sound does not read it."""

    tag: str | None = None


@dataclass(frozen=True)
class SwapStream(Effect):
    """The track on the deck plays on from `stream`, the same audio, from the end of
    what the deck holds, with no DeckStarted, and a SeekDeck after it opens `stream`.
    Near the end of `duration`, once the stream before was read to its end, or when
    `stream` gives no audio there, the track plays on from the stream before. On an
    empty deck, nothing changes. When the sound measures the stream before but has
    not measured it whole, and `stream` is a file, it also aims the deck at the
    loudness of the whole file, as after a LoadDeck: a measure it already holds, or a
    new one. It stops measuring the stream before once it plays from `stream`."""

    stream: str
    duration: float | None


@dataclass(frozen=True)
class DeckEnded(Event, feature="queue"):
    """The track that the LoadDeck in `of` put on the deck ended, repeat off, at
    `frame` of the sound and second `seconds`. `of` stays that LoadDeck after a
    SeekDeck: two DeckEnded with one `of` are two ends, as a SeekDeck at the end
    plays it again. After an AdoptDeck, `of` is the AdoptDeck."""

    of: LoadDeck | AdoptDeck
    frame: int
    seconds: float


@dataclass(frozen=True)
class DeckStarved(Event, feature="playback"):
    """The deck played the last block it had of the track that the LoadDeck in `of` put
    on it, and is silent until more of its stream comes. A ResumeDeck that finds the
    deck still with no block sends it again. After an AdoptDeck, `of` is the
    AdoptDeck."""

    of: LoadDeck | AdoptDeck


@dataclass(frozen=True)
class DeckFed(Event, feature="playback"):
    """The deck in `of` plays again after a DeckStarved. None comes when a DeckEnded or
    a DeckHandedOver came first."""

    of: LoadDeck | AdoptDeck


@dataclass(frozen=True)
class MarkDeck(Effect):
    """DeckMarked comes once, at the block in which the deck plays second `seconds` of
    its track, or at its next block when it is already past it. A paused deck waits. A
    new MarkDeck replaces the one before, and a LoadDeck, a SeekDeck or a StopDeck takes
    it away. It never comes on an empty deck, nor when the track ends first."""

    seconds: float


@dataclass(frozen=True)
class DeckMarked(Event):
    """The deck reaches the second of the MarkDeck in `of` in the block at `frame` of
    the sound, or was already past it."""

    of: MarkDeck
    frame: int


@dataclass(frozen=True)
class SendVoicePreset(Effect):
    """The sound writes `data`, the preset of the voice effect, to the ring, for the
    filter. With no ring, it runs `app`, the same effect at 48 kHz, through voz.dll,
    for the headphones. When the filter refuses `data`, or `data` is empty and `app`
    is not, it runs `app` for the game too, in place of the raw voice."""

    data: bytes
    app: bytes


@dataclass(frozen=True)
class VoicePresetTaken(Event):
    """The filter answered the preset with error: 0 is taken. With no ring, the sound
    answers at once with NO_FILTER. `by_app` says what the app does with the voice:
    `chain` runs it through the chain of `app`, `missing` would and has no voz.dll,
    `none` runs nothing."""

    of: SendVoicePreset
    error: int
    by_app: ByApp


@dataclass(frozen=True)
class VoiceByAppFailed(Event, feature="voice"):
    pass


@dataclass(frozen=True)
class MicRateChanged(Event, feature="voice"):
    """The filter reads the microphone at a new rate, in Hz above 0. A new ring or a
    new microphone sends it again, also with the same rate."""

    hz: int


@dataclass(frozen=True)
class FilterReaderLost(Event, feature="devices"):
    """The sound sees no filter read the ring, or a new open of the devices began."""


@dataclass(frozen=True)
class FilterReaderBack(Event, feature="devices"):
    """The sound sees a filter read the ring, or the devices opened while one did."""


@dataclass(frozen=True)
class AwaitWaveform(Effect):
    """The command that asks for a waveform waits `wait` seconds from now, while `find`
    looks for its file. The DrawWaveform of that file names the same `find`."""

    find: Effect
    wait: float


@dataclass(frozen=True)
class DrawWaveform(Effect):
    """The waveform worker decodes the file unless `kept` names a cached waveform.
    For a temporary download it can complete the cached columns from the finished
    file on the deck. `wait` is how many seconds from now the command that asks waits.
    With `find`, the effect that found the file, the wait is the one its AwaitWaveform
    started. A file whose turn comes later than that is not opened."""

    stream: str
    kept: bool = False
    wait: float = math.inf
    find: Effect | None = None


@dataclass(frozen=True)
class WaveformDrawn(Event):
    """columns holds the columns of the waveform in base64."""

    of: DrawWaveform
    columns: str


@dataclass(frozen=True)
class WaveformFailed(Event):
    """No waveform came from the stream, and reason says why."""

    of: DrawWaveform
    reason: str


@dataclass(frozen=True)
class FileReleased(Event, feature="library"):
    """The last reader the sound had on the stream closed, and its child exited: the
    deck, a waveform, or a quick sound from its request to its end."""

    stream: str


@dataclass(frozen=True)
class LoudnessMeasured(Event, feature="library"):
    """The loudness in LUFS of the whole track the LoadDeck put on the deck, read from
    second 0 to its end. After an AdoptDeck, `of` is the AdoptDeck."""

    of: LoadDeck | AdoptDeck
    lufs: float


@dataclass(frozen=True)
class GainAimed(Event, feature="playback"):
    """The deck aims the track that the LoadDeck in `of` put on it at `db` decibels,
    which the music takes while SetAutoLevel is on. It comes right after the
    DeckStarted when the load brought a loudness or the stream was measured before the
    start, or right after the DeckHandedOver that put it on air, at the gain of its
    loudness or else of the plan, then at each new measure but a guess of the stream
    that comes once the deck has the loudness of the whole track. After an AdoptDeck,
    `of` is the AdoptDeck."""

    of: LoadDeck | AdoptDeck
    db: float


@dataclass(frozen=True)
class PlayQuickSound(Effect):
    """The stream plays over the music for `seconds`, or to its end when that comes
    first. It takes the gain and the duck of the music, and plays in the headphones
    when the music does. Eight play at once: a ninth stops the oldest, with no
    QuickSoundEnded for it. `tag` belongs to whoever asks, the ref of the record: it
    comes back in `of`, and the sound does not read it."""

    stream: str
    seconds: float
    tag: str


@dataclass(frozen=True)
class QuickSoundEnded(Event):
    """The quick sound in `of` ended by itself, or gave no sound and ended at once."""

    of: PlayQuickSound


@dataclass(frozen=True)
class SilenceQuickSounds(Effect):
    """Every quick sound stops at once, with no QuickSoundEnded."""


@dataclass(frozen=True)
class DuckMusic(Effect):
    """The music goes down `db` decibels for `ms` milliseconds, in the game and in the
    headphones, then back by itself: down in one block, back at 20 dB a second. One's
    own voice in the headphones stays as it is. A new one replaces the one before, and
    zero in either ends it."""

    db: float
    ms: int


@dataclass(frozen=True)
class SendTestTone(Effect):
    """A beep of 0.4 s at 880 Hz and -18 dBFS, with a 20 ms ramp at each end, in what
    the game hears, not through the gain or the duck of the music. A new one starts it
    over. With the voice muted, nothing plays; muting the voice during the beep cuts
    the rest, which does not play when the voice comes back."""


@dataclass(frozen=True)
class ToneSent(Event):
    """`readers` counts the filters that read the ring when the sound took the request
    in `of`. The event comes even when a mute got there first, and no beep plays."""

    of: SendTestTone
    readers: int


@dataclass(frozen=True)
class SetMonitor(Effect):
    """On, the music plays in the headphones too, at the level it already has."""

    on: bool


@dataclass(frozen=True)
class SetMonitorGain(Effect):
    """The level of the music in the headphones, from 0 to 1, also while SetMonitor
    is off."""

    level: float


@dataclass(frozen=True)
class SetAutoLevel(Effect):
    """On, each track plays at one loudness, raised by at most 9 dB. Off, each plays
    as it came. The switch moves the gain of the track playing on a ramp."""

    on: bool


@dataclass(frozen=True)
class MuteVoice(Effect):
    """On, the voice no longer reaches the game. One's own voice in the headphones
    goes on."""

    on: bool


@dataclass(frozen=True)
class ShareRawVoice(Effect):
    """On, the raw voice of the microphone may go to the session while the voice is not
    muted. Off, none of it goes."""

    on: bool


@dataclass(frozen=True)
class SetVoiceMonitor(Effect):
    """On, one's own voice plays in the headphones with the voice effect, also with
    SetMonitor off, at the level it already has."""

    on: bool


@dataclass(frozen=True)
class SetVoiceMonitorGain(Effect):
    """The level of one's own voice in the headphones, from 0 to 1, also while
    SetVoiceMonitor is off."""

    level: float


@dataclass(frozen=True)
class Grid:
    """The beats of a stretch of a track, in seconds of the track: `bpm` a minute, one
    every `period`, one of them at `phase`, from `start` to `end`."""

    bpm: float
    period: float
    phase: float
    start: float
    end: float


@dataclass(frozen=True)
class Plan:
    """How a transition plays, in seconds. With `beat`, the first beat of the next
    track falls on a beat of the one going out; without it, only the volumes cross, and
    `reason`, when set, says why the beat was not used. The next track starts at `at`
    of the one going out, from its own `start`, at `speed` for `held`, then back to 1
    from 1 + `lift` on a half cosine of `ramp`. From `cross`, the one going out stays
    full for `hold_out` and is silent at `fade_out`; the next one rises in `fade_in` to
    `in_level`, and is full at `full_at`. `bass` holds the start and the end of the
    bass swap. The one going out plays the overlap at `speed_out`: from its second
    `ramp_out_at`, it goes from 1 to `speed_out` on a half cosine of `ramp_out`."""

    beat: bool
    at: float
    start: float
    cross: float
    speed: float
    held: float
    ramp: float
    lift: float
    fade_out: float
    fade_in: float
    hold_out: float
    in_level: float
    full_at: float
    bass: tuple[float, ...] | None
    grid_out: Grid | None
    grid_in: Grid | None
    reason: (
        Literal[
            "no_end",
            "short_end",
            "short_start",
            "unsteady_end",
            "unsteady_start",
            "far_tempos",
            "no_phase",
            "failed",
        ]
        | None
    )
    speed_out: float = 1.0
    ramp_out: float = 0.0
    ramp_out_at: float = 0.0


@dataclass(frozen=True)
class PrepareTransition(Effect):
    """The sound opens the stream of `load` for the deck not on air, without playing
    it, and plans off the sound thread the transition from the track on air to it."""

    load: LoadDeck


@dataclass(frozen=True)
class TransitionPlanned(Event):
    """The transition is planned, and `plan` says how it plays."""

    of: PrepareTransition
    plan: Plan


@dataclass(frozen=True)
class TransitionFailed(Event):
    """No transition was planned, and `reason` says why. The track on air plays on to
    its end."""

    of: PrepareTransition
    reason: str


@dataclass(frozen=True)
class ArmTransition(Effect):
    """The planned transition plays, and DeckHandedOver, TransitionEnded or
    TransitionMissed say how it went. `qid`, the entry that comes on air, and `tag`,
    which belongs to whoever asks, come back in `of`."""

    qid: str
    tag: str | None = None


@dataclass(frozen=True)
class DeckHandedOver(Event, feature="transition"):
    """The next track went on air at `frame` of the sound, at its second `seconds`, with
    the track going out at second `out_seconds`. The one going out plays on under it
    to the end of the transition, and gives no DeckEnded. Its audio was read to its
    second `file_end`, which is before its length when the stream was given up; None
    when nothing says it. It comes also after a DropTransition that reached the sound
    too late."""

    of: ArmTransition
    frame: int
    seconds: float
    out_seconds: float
    file_end: float | None = None


@dataclass(frozen=True)
class TransitionEnded(Event, feature="transition"):
    """The transition ended at `frame` of the sound, with the next track at second
    `seconds` right after it, or where it stopped. `whole` is False when a command to a
    deck cut it, or when it was cancelled before the handover."""

    of: ArmTransition
    frame: int
    seconds: float
    whole: bool


@dataclass(frozen=True)
class TransitionMissed(Event):
    """The deck on air had already passed the last block the plan could start from.
    Nothing changed, and the track on air plays on to its end."""

    of: ArmTransition


@dataclass(frozen=True)
class DropTransition(Effect):
    """The next track and its plan go. An armed transition the sound has not handed
    over yet ends with TransitionEnded, `whole` False; one handed over plays on to its
    end."""
