from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck, Measure
from ritmelli.audio.core.limiter import Limiter
from ritmelli.audio.core.meters import Levels
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.messages import (
    BLOCK,
    CHANNELS,
    RATE,
    AudioCommand,
    AudioEvent,
    AutoGain,
    CancelTransition,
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
    MonitorMusic,
    MonitorVoice,
    Moved,
    MusicGain,
    NotifyAt,
    Preset,
    QuickSoundDone,
    QuickSoundPlay,
    QuickSoundsQuiet,
    ReachedMark,
    SpliceDone,
    Started,
    StartTransition,
    Starved,
    Tone,
    TransitionLate,
    Unload,
)


class Out(NamedTuple):
    game: NDArray[np.float32]
    headphones: NDArray[np.float32] | None


@dataclass
class Loaded:
    token: int
    started: bool = False
    over: bool = False
    cut: bool = False
    paused: bool = False
    says_starved: bool = False
    starved: bool = False
    cued: bool = False
    played: int = 0
    jump: Jump | None = None
    measure: Measure | None = None
    gain: float | None = None
    goal_db: float = 0.0
    whole: bool = False
    mark: NotifyAt | None = None


@dataclass
class Decoded:
    audio: NDArray[np.float32] | None


type Slots = Mapping[int, Decoded]


@dataclass
class OnTop:
    token: int
    slot: int
    frame: int


class Mixer:
    _live: NDArray[np.float32] | None = None

    def __init__(
        self,
        decks: Sequence[Deck],
        splice: Splice,
        levels: Levels,
        inbox: deque[AudioCommand],
        outbox: deque[AudioEvent],
        slots: Slots,
        ramp_db_s: float,
        limit_ahead: int,
        limit_release_s: float,
        most: int,
        tone_s: float,
        tone_hz: float,
        tone_db: float,
        tone_ramp_s: float,
        duck_back_db_s: float,
    ) -> None:
        self._decks = decks
        self.splice = splice
        self._levels = levels
        self._inbox = inbox
        self._outbox = outbox
        self._loaded: list[Loaded | None] = [None for _ in decks]
        self._loop = False
        self._gain = 0.0
        self._music = np.zeros((BLOCK, CHANNELS), np.float32)
        self._raw = np.zeros((BLOCK, CHANNELS), np.float32)
        self._lifted = np.zeros((BLOCK, CHANNELS), np.float32)
        self._auto_gain = True
        self._step = 10 ** (ramp_db_s * BLOCK / RATE / 20)
        self._steps = np.linspace(0.0, 1.0, BLOCK)[:, None]
        self._ramp, self._next_ramp = (
            np.ones_like(self._steps),
            np.ones_like(self._steps),
        )
        self._limiter = Limiter(limit_ahead, limit_release_s)
        self._game = np.zeros((BLOCK, CHANNELS), np.float32)
        self._headphones = np.zeros((BLOCK, CHANNELS), np.float32)
        self._voice = np.zeros((BLOCK, CHANNELS), np.float32)
        self._silence = np.zeros(BLOCK, np.float32)
        self._heard: NDArray[np.float32] | None = None
        self._game_voice: NDArray[np.float32] | None = None
        self._music_level = 0.0
        self._voice_level = 0.0
        self._slots = slots
        self._most = most
        self._on_top: list[OnTop] = []
        self._ducking: tuple[float, int] | None = None
        self._ducked, self._back = 1.0, 10 ** (duck_back_db_s * BLOCK / RATE / 20)
        t = np.arange(int(tone_s * RATE)) / RATE
        edges = np.minimum(1.0, np.minimum(t, tone_s - t) / tone_ramp_s)
        tone = 10 ** (tone_db / 20) * np.sin(2 * np.pi * tone_hz * t) * edges
        self._tone = tone.astype(np.float32)
        self._toned, self.tones_taken = len(self._tone), list[int]()
        self.mute = False
        self.preset: Preset | None = None
        self.frame, self.aired, self.out_seconds = 0, 0, 0.0
        self.on_air = 0
        self._armed: tuple[StartTransition, Loaded, Loaded] | None = None
        self._splicing: tuple[StartTransition, Loaded, Loaded] | None = None

    @property
    def seconds(self) -> float:
        if self._splicing is not None:
            return self.splice.seconds
        return self._decks[self.on_air].seconds

    def voice(
        self, block: NDArray[np.float32] | None, to_game: bool, to_headphones: bool
    ) -> None:
        self._heard = block if to_headphones else None
        self._game_voice = block if to_game else None

    def live(self, block: NDArray[np.float32]) -> None:
        self._live = block

    def render(self) -> Out:
        while self._inbox:
            self._apply(self._inbox.popleft())
        self._music.fill(0.0)
        self._raw.fill(0.0)
        self._hand_over()
        self._play_splice()
        for index, loaded in enumerate(self._loaded):
            if loaded is not None and not loaded.over:
                self._measured(self._decks[index], loaded)
                if not (loaded.cued or (loaded.paused and loaded.started)):
                    self._play(self._decks[index], loaded)
                else:
                    self._decks[index].weigh_offer()
        self._limiter.limit(self._music, self._raw)
        self._on_top = [on_top for on_top in self._on_top if self._plays(on_top)]
        ducking = self._ducking
        goal = ducking[0] if ducking is not None and self.frame < ducking[1] else 1.0
        duck = min(goal, self._ducked * self._back)
        track = max(self._gain, self._music_level) * duck
        np.multiply(self._music, track, out=self._game)
        self._levels.hear("track", self._game)
        np.multiply(self._music, self._gain, out=self._game)
        np.multiply(self._steps, duck - self._ducked, out=self._ramp)
        np.add(self._ramp, self._ducked, out=self._ramp)
        np.multiply(self._game, self._ramp, out=self._game)
        self._ducked = duck
        self._beep()
        if self._game_voice is not None and not self.mute:
            np.add(self._game, self._game_voice[:, None], out=self._game)
        if self._live is not None:
            self._game += self._live[:, None]
            self._live = None
        np.clip(self._game, -1.0, 1.0, out=self._game)
        self._levels.hear("out", self._game)
        heard = self._heard
        self._levels.hear("mic", self._silence if heard is None else heard)
        self.frame += BLOCK
        return Out(self._game, self._headphones_of(heard))

    def _headphones_of(
        self, heard: NDArray[np.float32] | None
    ) -> NDArray[np.float32] | None:
        if not (self._music_level or self._voice_level):
            return None
        np.multiply(self._music, self._music_level, out=self._headphones)
        np.multiply(self._headphones, self._ramp, out=self._headphones)
        if heard is not None:
            np.multiply(heard[:, None], self._voice_level, out=self._voice)
            np.add(self._headphones, self._voice, out=self._headphones)
        return np.clip(self._headphones, -1.0, 1.0, out=self._headphones)

    def _plays(self, on_top: OnTop) -> bool:
        audio = self._slots[on_top.slot].audio
        if audio is None:
            return True
        start = on_top.frame
        end = on_top.frame = min(start + BLOCK, len(audio))
        part = self._music[: end - start]
        np.add(part, audio[start:end], out=part)
        if end == len(audio):
            self._outbox.append(QuickSoundDone(on_top.token, on_top.slot, True))
        return end < len(audio)

    def _beep(self) -> None:
        start = self._toned
        end = self._toned = min(start + BLOCK, len(self._tone))
        part = self._game[: end - start]
        np.add(part, self._tone[start:end, None], out=part)

    def _apply(self, command: AudioCommand) -> None:
        match command:
            case Load():
                self._limiter.clear()
                self._settle(self._loaded[command.deck])
                self._take_over(command.deck)
                self._decks[command.deck].switch(command.generation, command.seconds)
                self._loaded[command.deck] = Loaded(
                    command.token, paused=command.paused
                )
                self._loop = False
            case Unload():
                self._limiter.clear()
                self._settle(self._loaded[command.deck])
                self._take_over(command.deck)
                self._loaded[command.deck] = None
            case Hold():
                seconds = self._pause(command.deck, True)
                self._outbox.append(Held(command.token, self.frame, seconds))
            case Continue():
                self._pause(command.deck, False)
                self._hand_over()
                self._outbox.append(Continued(command.token, self.frame, self.seconds))
            case Jump():
                self._jump(command)
            case NotifyAt():
                self._mark(command)
            case Loop():
                if command.on:
                    self._unarm()
                self._loop = command.on
            case _:
                self._apply_mix(command)

    def _apply_mix(self, command: AudioCommand) -> None:
        match command:
            case MusicGain():
                self._gain = command.level
            case MonitorMusic():
                self._music_level = command.level if command.on else 0.0
            case MonitorVoice():
                self._voice_level = command.level if command.on else 0.0
            case CutVoice():
                self.mute = command.on
                if command.on:
                    self._toned = len(self._tone)
            case Preset():
                self.preset = command
            case AutoGain():
                self._auto_gain = command.on
            case DeckGain():
                self._aim(command)
            case _:
                self._apply_top(command)

    def _apply_top(self, command: AudioCommand) -> None:
        match command:
            case QuickSoundPlay():
                self._on_top.append(OnTop(command.token, command.slot, 0))
                self._stop(len(self._on_top) - self._most)
            case QuickSoundsQuiet():
                self._stop(len(self._on_top))
            case DuckGame():
                until = self.frame + command.frames
                self._ducking = (10 ** (-command.db / 20), until)
            case Tone():
                self._toned = len(self._tone) if self.mute else 0
                self.tones_taken.append(command.token)
            case _:
                self._apply_transition(command)

    def _apply_transition(self, command: AudioCommand) -> None:
        match command:
            case StartTransition():
                self._arm(command)
            case CancelTransition():
                self._cancel(command.token)
            case _:
                pass

    def _arm(self, start: StartTransition) -> None:
        out = self._loaded[start.out_deck]
        if out is None or out.over or out.played >= start.latest_block:
            self._outbox.append(TransitionLate(start.token))
            return
        deck = self._decks[start.in_deck]
        deck.switch(start.in_generation, start.in_seconds)
        measure = deck.measure
        into = Loaded(
            start.in_token,
            started=True,
            says_starved=True,
            cued=True,
            played=start.in_from_block,
            measure=measure,
            gain=self._gain_of(start.in_db),
            goal_db=start.in_db if measure is None else measure.gain_db,
        )
        self._loaded[start.in_deck] = into
        self._armed = (start, out, into)

    def _cancel(self, token: int) -> None:
        if self._armed is None or self._armed[0].token != token:
            return
        start = self._armed[0]
        self._armed = None
        self._loaded[start.in_deck] = None
        self._outbox.append(SpliceDone(token, self.frame, start.in_seconds, False))

    def _unarm(self) -> None:
        if self._armed is not None:
            self._cancel(self._armed[0].token)

    def _cut(self) -> None:
        self._unarm()
        if self._splicing is None:
            return
        start, into, _ = self._splicing
        self._splicing, into.cued = None, False
        self.splice.stop()
        cut = SpliceDone(start.token, self.frame, self.splice.seconds, False)
        self._outbox.append(cut)

    def _take_over(self, deck: int) -> None:
        on_air = self._loaded[self.on_air]
        if self._splicing is not None or on_air is None or on_air.over:
            self._loaded[self.on_air] = None
            self.on_air = deck
        self._cut()

    def _hand_over(self) -> None:
        if self._armed is None:
            return
        start, out, into = self._armed
        deck = self._decks[start.out_deck]
        if out.paused or (out.played < start.at_block and not deck.ended):
            return
        self._armed, self._splicing = None, (start, into, out)
        self._loaded[start.out_deck] = None
        self.on_air, self._loop, self.aired = start.in_deck, False, self.frame
        self.out_seconds = deck.seconds
        self.splice.start(start.splice_generation)
        handed = HandedOver(start.token, self.frame, self.splice.seconds, deck.seconds)
        self._outbox.append(handed)
        measure = into.measure
        if measure is not None:
            if measure.whole:
                into.whole = True
            self._outbox.append(Measured(into.token, measure.lufs, measure.whole))

    def _play_splice(self) -> None:
        if self._splicing is None:
            return
        start, into, out = self._splicing
        if into.paused:
            return
        block = self.splice.take()
        if block is None:
            self._splicing, into.cued = None, False
            seconds = self._decks[start.in_deck].seconds
            self._outbox.append(SpliceDone(start.token, self.frame, seconds, True))
        else:
            out_gain, in_gain = self.splice.gains
            self._measured(self._decks[start.out_deck], out)
            self._measured(self._decks[start.in_deck], into)
            self._ramp_to(into, in_gain, self._next_ramp)
            np.multiply(block, self._next_ramp, out=self._lifted)
            np.add(self._music, self._lifted, out=self._music)
            self._ramp_to(out, out_gain, self._ramp)
            np.subtract(self._ramp, self._next_ramp, out=self._ramp)
            np.multiply(self.splice.outgoing, self._ramp, out=self._lifted)
            np.add(self._music, self._lifted, out=self._music)

    def _stop(self, count: int) -> None:
        for _ in range(count):
            on_top = self._on_top.pop(0)
            self._outbox.append(QuickSoundDone(on_top.token, on_top.slot, False))

    def _aim(self, command: DeckGain) -> None:
        loaded = self._loaded[command.deck]
        if loaded is not None:
            loaded.goal_db = command.db
            loaded.whole = True

    def _mark(self, command: NotifyAt) -> None:
        loaded = self._loaded[command.deck]
        if loaded is not None:
            loaded.mark = command

    def _pause(self, index: int, paused: bool) -> float:
        loaded = self._loaded[self.on_air if self._splicing is not None else index]
        if loaded is None:
            return 0.0
        loaded.paused = paused and not loaded.over
        if loaded.starved:
            loaded.says_starved = True
        return self.seconds

    def _jump(self, jump: Jump) -> None:
        loaded = self._loaded[jump.deck]
        if loaded is None:
            self._outbox.append(Moved(jump.token, self.frame, 0.0))
            return
        self._cut()
        self._settle(loaded)
        self._limiter.clear()
        self._decks[jump.deck].switch(jump.generation, jump.seconds)
        loaded.over = False
        if not loaded.starved:
            loaded.says_starved = False
        loaded.jump = jump
        loaded.mark = None
        loaded.played = 0
        if loaded.paused:
            self._settle(loaded)

    def _settle(self, loaded: Loaded | None) -> None:
        if loaded is not None and loaded.jump is not None:
            jump = loaded.jump
            loaded.jump = None
            self._outbox.append(Moved(jump.token, self.frame, jump.seconds))

    def _measured(self, deck: Deck, loaded: Loaded) -> None:
        measure, said = deck.measure, loaded.measure
        if measure is not None and (said is None or said[1:] != measure[1:]):
            loaded.measure = measure
            if measure.whole or not loaded.whole:
                loaded.goal_db, loaded.whole = measure.gain_db, measure.whole
            self._outbox.append(Measured(loaded.token, measure.lufs, measure.whole))

    def _play(self, deck: Deck, loaded: Loaded) -> None:
        if self._loop:
            deck.rewind()
        seconds = deck.seconds
        block = deck.peek() if loaded.paused else deck.take()
        failed = deck.failed
        loaded.cut = deck.cut_generation == deck.generation
        if block is not None:
            if not loaded.started:
                loaded.started, self.aired = True, self.frame
                self._outbox.append(Started(loaded.token, self.frame, seconds))
            self._settle(loaded)
            if loaded.paused:
                return
            if loaded.starved:
                loaded.starved = False
                self._outbox.append(Fed(loaded.token))
            loaded.says_starved = True
            loaded.played += 1
            self._lift(loaded, block)
            self._reach(deck, loaded)
        elif failed is not None and not loaded.started:
            loaded.over = True
            self._outbox.append(Failed(loaded.token, failed))
        elif failed is not None or (deck.ended and not self._loop):
            self._measured(deck, loaded)
            self._settle(loaded)
            loaded.over, loaded.starved = True, False
            self._outbox.append(Ended(loaded.token, self.frame, deck.seconds))
        elif loaded.says_starved:
            loaded.says_starved, loaded.starved = False, True
            self._outbox.append(Starved(loaded.token, self.frame))

    def _reach(self, deck: Deck, loaded: Loaded) -> None:
        mark = loaded.mark
        if mark is not None and deck.seconds > mark.seconds:
            loaded.mark = None
            self._outbox.append(ReachedMark(mark.token, self.frame))

    def _gain_of(self, db: float) -> float:
        return 10 ** ((db if self._auto_gain else 0.0) / 20)

    def _lift(self, loaded: Loaded, block: NDArray[np.float32]) -> None:
        self._ramp_to(loaded, 1.0, self._ramp)
        np.multiply(block, self._ramp, out=self._lifted)
        np.add(self._music, self._lifted, out=self._music)
        np.add(self._raw, block, out=self._raw)

    def _ramp_to(
        self, loaded: Loaded, rendered: float, ramp: NDArray[np.float64]
    ) -> None:
        goal = self._gain_of(loaded.goal_db)
        gain = goal if loaded.gain is None else loaded.gain
        loaded.gain = min(max(goal, gain / self._step), gain * self._step)
        np.power(loaded.gain / gain, self._steps, out=ramp)
        np.multiply(ramp, gain / rendered, out=ramp)
