import math
import sys
import time
from base64 import b64encode
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from itertools import count
from threading import RLock
from typing import NamedTuple, Protocol, cast

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.core.meters import Meter
from ritmelli.audio.effects import (
    PREPARED,
    AdoptDeck,
    ArmTransition,
    AwaitWaveform,
    DeckEnded,
    DeckFailed,
    DeckFed,
    DeckHandedOver,
    DeckMarked,
    DeckMoved,
    DeckPaused,
    DeckResumed,
    DeckStarted,
    DeckStarved,
    DrawWaveform,
    DropTransition,
    DuckMusic,
    FileReleased,
    FilterReaderBack,
    FilterReaderLost,
    GainAimed,
    LoadDeck,
    LoudnessMeasured,
    MarkDeck,
    MicRateChanged,
    MuteVoice,
    PauseDeck,
    Plan,
    PlayQuickSound,
    PositionRead,
    PrepareTransition,
    QuickSoundEnded,
    ReadPosition,
    RepeatDeck,
    ResumeDeck,
    SeekDeck,
    SendTestTone,
    SendVoicePreset,
    SetAutoLevel,
    SetMonitor,
    SetMonitorGain,
    SetMusicGain,
    SetVoiceMonitor,
    SetVoiceMonitorGain,
    ShareRawVoice,
    SilenceQuickSounds,
    StopDeck,
    SwapStream,
    ToneSent,
    TransitionEnded,
    TransitionFailed,
    TransitionMissed,
    TransitionPlanned,
    VoiceByAppFailed,
    VoicePresetTaken,
    WaveformDrawn,
    WaveformFailed,
)
from ritmelli.audio.feeder import Feed
from ritmelli.audio.growing import streaming
from ritmelli.audio.loudness.meter import gain_db
from ritmelli.audio.messages import (
    RATE,
    AudioCommand,
    AudioEvent,
    AutoGain,
    ChainFailed,
    Continue,
    Continued,
    CutVoice,
    DeckGain,
    DuckGame,
    Ended,
    Failed,
    Fed,
    HandedOver,
    Held,
    Hold,
    Jump,
    Load,
    Loop,
    Measured,
    MicRate,
    MonitorMusic,
    MonitorVoice,
    Moved,
    MusicGain,
    NotifyAt,
    Preset,
    PresetTaken,
    QuickSoundDone,
    QuickSoundsQuiet,
    ReachedMark,
    ReadersChanged,
    Released,
    ShareVoice,
    SpliceDone,
    Started,
    StartTransition,
    Starved,
    Tone,
    ToneTaken,
    TransitionLate,
    Unload,
)
from ritmelli.audio.transition.planner import Planned
from ritmelli.audio.tuning import SWAP_BEFORE_END_S
from ritmelli.audio.waveform import Done
from ritmelli.kernel import Effect, Emit, Event, runs

type MeasureFile = Callable[[str, Callable[[float | None], None]], Callable[[], None]]


class Armed(NamedTuple):
    start: StartTransition
    arm: ArmTransition
    load: LoadDeck
    feed: Feed
    file_end: float


class Controls(Protocol):
    def send(self, command: AudioCommand) -> None: ...

    def feed(self, deck: int, feed: Feed) -> None: ...

    def halt(self, deck: int) -> None: ...

    def swap(self, deck: int, feed: Feed, before: float) -> None: ...

    def meter(self) -> Meter | None: ...

    def set_repeat(self, deck: int, on: bool) -> None: ...

    def waveform(self, stream: str, done: Done, kept: bool, until: float) -> None: ...

    def quick_sound(self, token: int, stream: str, seconds: float) -> None: ...

    def prepare(
        self,
        feed: Feed,
        lufs: tuple[float | None, float | None],
        done: Callable[[Planned | Plan], None],
    ) -> None: ...

    def arm(self, start: StartTransition) -> None: ...

    def play_prepared(self, deck: int, generation: int) -> bool: ...

    def drop(self) -> None: ...

    def remember(self, key: str, lufs: float) -> None: ...

    def measured_whole(self, key: str) -> bool: ...


class Attached:
    def __init__(self, sound: Controls, post: Emit, measure_file: MeasureFile) -> None:
        self.sound = sound
        self.post = post
        self.measure_file = measure_file
        self.measuring: dict[str, Callable[[], None]] = {}
        self.killed: set[str] = set()
        self.measured: dict[str, float] = {}
        self.waiting: tuple[PrepareTransition, Emit] | None = None
        self.deck = 0
        self.tokens = count(1)
        self.generations = count(1)
        self.loads: dict[int, LoadDeck | AdoptDeck] = {}
        self.fed: Feed | None = None
        self.answers: dict[int, Callable[[int, float], Event]] = {}
        self.marks: dict[int, MarkDeck] = {}
        self.monitor_voice = MonitorVoice(on=False, level=0.0)
        self.monitor_music = MonitorMusic(on=False, level=0.0)
        self.quick_sounds: dict[int, PlayQuickSound] = {}
        self.tones: dict[int, SendTestTone] = {}
        self.presets: dict[int, SendVoicePreset] = {}
        self.readers = 0
        self.whole_token = 0
        self.goals: dict[int, float] = {}
        self.started_token = 0
        self.lufs: float | None = None
        self.next_deck: tuple[LoadDeck, Feed] | None = None
        self.prepared: tuple[LoadDeck, Feed, Planned] | None = None
        self.armed: dict[int, Armed] = {}
        self.splicing: dict[int, ArmTransition] = {}
        self.held: list[Ended | Measured | Starved | Fed] | None = None
        self.awaited: dict[int, tuple[Effect, float]] = {}
        self.lock = RLock()

    def ask(self, answer: Callable[[int, float], Event]) -> int:
        token = next(self.tokens)
        self.answers[token] = answer
        return token


_attached: Attached | None = None


def attach(sound: Controls, post: Emit, measure_file: MeasureFile) -> None:
    global _attached
    _attached = Attached(sound, post, measure_file)


def _sound() -> Attached:
    if _attached is None:
        raise RuntimeError("the sound is not started")
    return _attached


def _locked[*Ts](run: Callable[[*Ts], None]) -> Callable[[*Ts], None]:
    def locked(*args: *Ts) -> None:
        with _sound().lock:
            run(*args)

    return locked


def meter() -> Meter | None:
    return None if _attached is None else _attached.sound.meter()


def _says_nothing_new(attached: Attached, event: Measured) -> bool:
    if event.whole:
        return (event.token, event.lufs) == (attached.whole_token, attached.lufs)
    return attached.whole_token in attached.loads


def _started(attached: Attached, load: LoadDeck, event: Started) -> None:
    attached.started_token = event.token
    attached.post(DeckStarted(load, event.frame, event.seconds))
    if attached.whole_token == event.token:
        attached.post(LoudnessMeasured(load, cast(float, attached.lufs)))
    if (goal := attached.goals.get(event.token)) is not None:
        attached.post(GainAimed(load, goal))


def _deck_said(load: LoadDeck | AdoptDeck, event: Ended | Starved | Fed) -> Event:
    match event:
        case Ended():
            return DeckEnded(load, event.frame, event.seconds)
        case Starved():
            return DeckStarved(load)
        case Fed():
            return DeckFed(load)


def _of_load(
    attached: Attached,
    load: LoadDeck | AdoptDeck,
    event: Started | Failed | Ended | Measured | Starved | Fed,
) -> None:
    match event:
        case Ended() | Measured() | Starved() | Fed() if attached.held is not None:
            attached.held.append(event)
        case Started() if isinstance(load, LoadDeck):
            _started(attached, load, event)
        case Failed() if isinstance(load, LoadDeck):
            attached.post(DeckFailed(load, event.reason))
        case Ended() | Starved() | Fed():
            attached.post(_deck_said(load, event))
        case Measured() if _says_nothing_new(attached, event):
            pass
        case Measured():
            if event.whole:
                attached.whole_token, attached.lufs = event.token, event.lufs
                if attached.started_token == event.token or isinstance(load, AdoptDeck):
                    attached.post(LoudnessMeasured(load, event.lufs))
            goal = gain_db(event.lufs)
            attached.goals[event.token] = goal
            if attached.started_token == event.token:
                attached.post(GainAimed(load, goal))
        case _:
            pass


@_locked
def on_event(event: AudioEvent) -> None:
    attached = _sound()
    match event:
        case Started() | Failed() | Ended() | Measured() | Starved() | Fed() if (
            load := attached.loads.get(event.token)
        ) is not None:
            _of_load(attached, load, event)
        case Held() | Continued() | Moved():
            answer = attached.answers.pop(event.token)
            attached.post(answer(event.frame, event.seconds))
        case ReachedMark():
            attached.post(DeckMarked(attached.marks.pop(event.token), event.frame))
        case PresetTaken() if (sent := attached.presets.get(event.token)) is not None:
            attached.post(VoicePresetTaken(sent, event.error, event.by_app))
        case ChainFailed():
            print("voice effect off: voz.dll gave a non-finite sample", file=sys.stderr)
            attached.post(VoiceByAppFailed())
        case MicRate():
            attached.post(MicRateChanged(event.hz))
        case ReadersChanged():
            before, attached.readers = attached.readers, event.count
            if bool(before) != bool(event.count):
                attached.post(FilterReaderBack() if event.count else FilterReaderLost())
        case Released():
            attached.post(FileReleased(event.stream))
        case _:
            _on_transition(attached, event)


def _on_transition(attached: Attached, event: AudioEvent) -> None:
    match event:
        case HandedOver() if (
            armed := attached.armed.pop(event.token, None)
        ) is not None:
            _handed_over(attached, event, armed)
        case SpliceDone() if (arm := _ending(attached, event.token)) is not None:
            attached.post(TransitionEnded(arm, event.frame, event.seconds, event.whole))
        case TransitionLate() if (
            armed := attached.armed.pop(event.token, None)
        ) is not None:
            attached.post(TransitionMissed(armed.arm))
        case _:
            _on_top(attached, event)


def _ending(attached: Attached, token: int) -> ArmTransition | None:
    armed = attached.armed.pop(token, None)
    return attached.splicing.pop(token, None) if armed is None else armed.arm


def _handed_over(attached: Attached, event: HandedOver, armed: Armed) -> None:
    start, arm, load, feed, file_end = armed
    attached.deck, attached.fed, attached.lufs = start.in_deck, feed, load.lufs
    attached.loads, attached.held = {start.in_token: load}, []
    attached.splicing = {event.token: arm}
    attached.started_token = start.in_token
    attached.post(
        DeckHandedOver(arm, event.frame, event.seconds, event.out_seconds, file_end)
    )
    attached.post(GainAimed(load, start.in_db))
    if load.lufs is None and (lufs := attached.measured.get(feed.stream)) is not None:
        _aim(attached, lufs)


def _aim(attached: Attached, lufs: float) -> None:
    attached.sound.send(DeckGain(attached.deck, gain_db(lufs)))
    for token, load in attached.loads.items():
        _of_load(attached, load, Measured(token, lufs, True))
    attached.lufs = lufs


def _on_top(attached: Attached, event: AudioEvent) -> None:
    match event:
        case QuickSoundDone():
            asked = attached.quick_sounds.pop(event.token)
            if event.ended:
                attached.post(QuickSoundEnded(asked))
        case ToneTaken():
            attached.post(ToneSent(attached.tones.pop(event.token), event.readers))
        case _:
            pass


@runs(SetMusicGain, rail="sound")
def set_music_gain(effect: SetMusicGain, _emit: Emit, /) -> None:
    _sound().sound.send(MusicGain(effect.level))


@runs(SetAutoLevel, rail="sound")
def set_auto_level(effect: SetAutoLevel, _emit: Emit, /) -> None:
    _sound().sound.send(AutoGain(effect.on))


def _measure(
    attached: Attached, stream: str, lufs: float | None, tag: str | None
) -> None:
    whole = tag is not None and attached.sound.measured_whole(tag)
    if lufs is None and not whole and not streaming(stream):
        if stream not in attached.measuring and stream not in attached.measured:
            done = partial(_file_measured, attached, stream, tag)
            attached.measuring[stream] = attached.measure_file(stream, done)


@_locked
def _file_measured(
    attached: Attached, stream: str, tag: str | None, lufs: float | None
) -> None:
    del attached.measuring[stream]
    on_air = attached.fed is not None and attached.fed.stream == stream
    if lufs is not None:
        attached.measured[stream] = lufs
        if tag is not None:
            attached.sound.remember(tag, lufs)
        if on_air:
            _aim(attached, lufs)
    if stream in attached.killed:
        attached.killed.remove(stream)
        _measure_again(attached, stream)
    _prepare(attached)


def _measure_again(attached: Attached, stream: str) -> None:
    fed, waiting = attached.fed, attached.waiting
    if fed is not None and fed.stream == stream:
        _measure(attached, stream, attached.lufs, fed.tag)
    if waiting is not None and waiting[0].load.stream == stream:
        _measure(attached, stream, waiting[0].load.lufs, waiting[0].load.tag)


def _stop_measure_going_off_air(attached: Attached, coming: str | None) -> None:
    fed = attached.fed
    if fed is not None and fed.stream != coming and fed.stream in attached.measuring:
        attached.measuring[fed.stream]()
        attached.killed.add(fed.stream)


def _feed(attached: Attached, load: LoadDeck) -> Feed:
    measure = load.lufs is None and (load.tag is not None or load.streaming)
    generation = next(attached.generations)
    return Feed(
        generation,
        load.stream,
        load.start,
        measure,
        load.repeat,
        load.tag,
        load.keep_waveform,
    )


@runs(LoadDeck, rail="sound")
@_locked
def load_deck(effect: LoadDeck, emit: Emit, /) -> None:
    attached = _sound()
    if effect.stream == PREPARED:
        _load_prepared(attached, effect, emit)
        return
    _stop_measure_going_off_air(attached, effect.stream)
    feed = _feed(attached, effect)._replace(retry_before=effect.retry_before)
    attached.sound.feed(attached.deck, feed)
    _loaded(attached, effect, feed, effect.lufs)
    _measure(attached, effect.stream, effect.lufs, effect.tag)


def _load_prepared(attached: Attached, effect: LoadDeck, emit: Emit) -> None:
    deck = 1 - attached.deck
    match attached.next_deck:
        case (load, feed) if attached.sound.play_prepared(deck, feed.generation):
            attached.deck = deck
            _loaded(attached, effect, feed, load.lufs)
        case _:
            emit(DeckFailed(effect, "no audio of the next track was read"))


def _loaded(
    attached: Attached, effect: LoadDeck, feed: Feed, lufs: float | None
) -> None:
    token = next(attached.tokens)
    attached.loads, attached.fed, attached.lufs = {token: effect}, feed, lufs
    attached.armed, attached.prepared, attached.held = {}, None, None
    attached.goals = {} if lufs is None else {token: gain_db(lufs)}
    attached.sound.send(
        Load(token, attached.deck, feed.generation, effect.start, effect.paused)
    )
    attached.sound.send(Loop(effect.repeat))
    if lufs is not None:
        attached.sound.send(DeckGain(attached.deck, gain_db(lufs)))
    elif (measured := attached.measured.get(feed.stream)) is not None:
        _aim(attached, measured)


@runs(StopDeck, rail="sound")
@_locked
def stop_deck(_effect: StopDeck, _emit: Emit, /) -> None:
    attached = _sound()
    _stop_measure_going_off_air(attached, None)
    attached.loads, attached.fed, attached.lufs = {}, None, None
    attached.armed, attached.prepared, attached.held = {}, None, None
    attached.sound.halt(attached.deck)
    attached.sound.send(Unload(next(attached.tokens), attached.deck))


@runs(PauseDeck, rail="sound")
def pause_deck(effect: PauseDeck, _emit: Emit, /) -> None:
    attached = _sound()
    asked = attached.ask(partial(DeckPaused, effect))
    attached.sound.send(Hold(asked, attached.deck))


@runs(ResumeDeck, rail="sound")
def resume_deck(effect: ResumeDeck, _emit: Emit, /) -> None:
    attached = _sound()
    asked = attached.ask(partial(DeckResumed, effect))
    attached.sound.send(Continue(asked, attached.deck))


@runs(SeekDeck, rail="sound")
def seek_deck(effect: SeekDeck, _emit: Emit, /) -> None:
    attached = _sound()
    token = attached.ask(partial(DeckMoved, effect))
    generation = next(attached.generations)
    if attached.fed is not None:
        attached.fed = attached.fed._replace(
            generation=generation,
            seconds=effect.seconds,
            measure=attached.fed.measure and attached.whole_token not in attached.loads,
        )
        attached.sound.feed(attached.deck, attached.fed)
    attached.sound.send(Jump(token, attached.deck, generation, effect.seconds))


@runs(SwapStream, rail="sound")
@_locked
def swap_stream(effect: SwapStream, _emit: Emit, /) -> None:
    attached = _sound()
    fed = attached.fed
    if fed is not None:
        attached.fed = fed.saved(effect.stream)
        duration = math.inf if effect.duration is None else effect.duration
        attached.sound.swap(attached.deck, attached.fed, duration - SWAP_BEFORE_END_S)
        if fed.measure and attached.whole_token not in attached.loads:
            if (lufs := attached.measured.get(effect.stream)) is not None:
                _aim(attached, lufs)
            _measure(attached, effect.stream, None, fed.tag)


@runs(RepeatDeck, rail="sound")
def repeat_deck(effect: RepeatDeck, _emit: Emit, /) -> None:
    attached = _sound()
    if attached.fed is not None:
        attached.fed = attached.fed._replace(repeat=effect.on)
    attached.sound.set_repeat(attached.deck, effect.on)


@runs(MarkDeck, rail="sound")
def mark_deck(effect: MarkDeck, _emit: Emit, /) -> None:
    attached = _sound()
    token = next(attached.tokens)
    attached.marks[token] = effect
    attached.sound.send(NotifyAt(token, attached.deck, effect.seconds))


@runs(ReadPosition, rail="sound")
def read_position(effect: ReadPosition, emit: Emit, /) -> None:
    attached = _sound()
    now = attached.sound.meter()
    seconds = now.seconds if now is not None and attached.fed is not None else 0.0
    emit(PositionRead(effect, seconds))


@runs(SendVoicePreset, rail="sound")
def send_voice_preset(effect: SendVoicePreset, _emit: Emit, /) -> None:
    attached = _sound()
    token = next(attached.tokens)
    attached.presets = {token: effect}
    attached.sound.send(Preset(token, effect.data, effect.app))


@runs(AwaitWaveform, rail="sound")
def await_waveform(effect: AwaitWaveform, _emit: Emit, /) -> None:
    attached, now = _sound(), time.monotonic()
    running = {key: each for key, each in attached.awaited.items() if each[1] > now}
    attached.awaited = running | {id(effect.find): (effect.find, now + effect.wait)}


@runs(DrawWaveform, rail="sound")
def draw_waveform(effect: DrawWaveform, emit: Emit, /) -> None:
    def done(columns: NDArray[np.uint8] | None, reason: str) -> None:
        if columns is None:
            emit(WaveformFailed(effect, reason))
        else:
            emit(WaveformDrawn(effect, b64encode(columns).decode()))

    attached, now = _sound(), time.monotonic()
    until = now + effect.wait
    if effect.find is not None:
        _, until = attached.awaited.pop(id(effect.find), (None, now))
    attached.sound.waveform(effect.stream, done, effect.kept, until)


@runs(MuteVoice, rail="sound")
def mute_voice(effect: MuteVoice, _emit: Emit, /) -> None:
    _sound().sound.send(CutVoice(effect.on))


@runs(ShareRawVoice, rail="sound")
def share_raw_voice(effect: ShareRawVoice, _emit: Emit, /) -> None:
    _sound().sound.send(ShareVoice(effect.on))


@runs(SetVoiceMonitor, rail="sound")
def set_voice_monitor(effect: SetVoiceMonitor, _emit: Emit, /) -> None:
    attached = _sound()
    attached.monitor_voice = replace(attached.monitor_voice, on=effect.on)
    attached.sound.send(attached.monitor_voice)


@runs(SetVoiceMonitorGain, rail="sound")
def set_voice_monitor_gain(gain: SetVoiceMonitorGain, _emit: Emit, /) -> None:
    attached = _sound()
    attached.monitor_voice = replace(attached.monitor_voice, level=gain.level)
    attached.sound.send(attached.monitor_voice)


@runs(SetMonitor, rail="sound")
def set_monitor(effect: SetMonitor, _emit: Emit, /) -> None:
    attached = _sound()
    attached.monitor_music = replace(attached.monitor_music, on=effect.on)
    attached.sound.send(attached.monitor_music)


@runs(SetMonitorGain, rail="sound")
def set_monitor_gain(gain: SetMonitorGain, _emit: Emit, /) -> None:
    attached = _sound()
    attached.monitor_music = replace(attached.monitor_music, level=gain.level)
    attached.sound.send(attached.monitor_music)


@runs(DuckMusic, rail="sound")
def duck_music(effect: DuckMusic, _emit: Emit, /) -> None:
    _sound().sound.send(DuckGame(effect.db, effect.ms * RATE // 1000))


@runs(SendTestTone, rail="sound")
def send_test_tone(effect: SendTestTone, _emit: Emit, /) -> None:
    attached = _sound()
    token = next(attached.tokens)
    attached.tones[token] = effect
    attached.sound.send(Tone(token))


@runs(PlayQuickSound, rail="sound")
def play_quick_sound(effect: PlayQuickSound, _emit: Emit, /) -> None:
    attached = _sound()
    token = next(attached.tokens)
    attached.quick_sounds[token] = effect
    attached.sound.quick_sound(token, effect.stream, effect.seconds)


@runs(SilenceQuickSounds, rail="sound")
def silence_quick_sounds(_effect: SilenceQuickSounds, _emit: Emit, /) -> None:
    _sound().sound.send(QuickSoundsQuiet())


@runs(PrepareTransition, rail="sound")
@_locked
def prepare_transition(effect: PrepareTransition, emit: Emit, /) -> None:
    attached = _sound()
    attached.waiting = (effect, emit)
    _measure(attached, effect.load.stream, effect.load.lufs, effect.load.tag)
    _prepare(attached)


def _prepare(attached: Attached) -> None:
    on_air = () if attached.fed is None else (attached.fed.stream,)
    if attached.waiting is not None:
        load = attached.waiting[0].load
        if not attached.measuring.keys() & {load.stream, *on_air}:
            (effect, emit), attached.waiting = attached.waiting, None
            kept = attached.measured.get(load.stream)
            lufs = kept if load.lufs is None else load.lufs
            feed = _feed(attached, load)
            attached.next_deck = (load, feed)
            done = partial(_planned, attached, effect, feed, emit)
            attached.sound.prepare(feed, (attached.lufs, lufs), done)


@_locked
def _planned(
    attached: Attached,
    effect: PrepareTransition,
    feed: Feed,
    emit: Emit,
    planned: Planned | Plan,
) -> None:
    match planned:
        case Plan():
            attached.sound.drop()
            emit(TransitionFailed(effect, str(planned.reason)))
        case Planned():
            attached.prepared = (effect.load, feed, planned)
            emit(TransitionPlanned(effect, planned.plan))


@runs(ArmTransition, rail="sound")
@_locked
def arm_transition(effect: ArmTransition, _emit: Emit, /) -> None:
    attached = _sound()
    match attached.prepared:
        case (load, feed, planned):
            start = StartTransition(
                token=next(attached.tokens),
                out_deck=attached.deck,
                in_deck=1 - attached.deck,
                in_token=next(attached.tokens),
                in_generation=feed.generation,
                in_from_block=planned.in_from_block,
                in_seconds=planned.in_seconds,
                in_db=planned.in_db if load.lufs is None else gain_db(load.lufs),
                at_block=planned.at_block,
                latest_block=planned.latest_block,
                splice_generation=feed.generation,
            )
            armed = Armed(start, effect, load, feed, planned.file_end)
            attached.armed[start.token] = armed
            attached.sound.arm(start)
        case None:
            pass


@runs(DropTransition, rail="sound")
@_locked
def drop_transition(_effect: DropTransition, _emit: Emit, /) -> None:
    attached = _sound()
    attached.waiting = None
    attached.sound.drop()


@runs(AdoptDeck, rail="sound")
@_locked
def adopt_deck(effect: AdoptDeck, _emit: Emit, /) -> None:
    attached = _sound()
    attached.loads = dict.fromkeys(attached.loads, effect)
    held, attached.held = attached.held or [], None
    for event in held:
        _of_load(attached, effect, event)
