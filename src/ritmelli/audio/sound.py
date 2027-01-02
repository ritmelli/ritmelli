import contextlib
import json
import math
import sys
import time
import traceback
from collections import Counter, OrderedDict, deque
from collections.abc import Callable, Sequence
from dataclasses import asdict, replace
from functools import partial
from pathlib import Path
from threading import Condition, Event, Lock, Thread

import numpy as np
from numpy.typing import NDArray

from ritmelli import diagnostics
from ritmelli.audio.beat.downbeat import Downbeat
from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.meters import Headroom, Laps, Levels, Meter
from ritmelli.audio.core.mixer import Loaded, Mixer, Out, Slots
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.device import Device
from ritmelli.audio.dried import PLAYING, Dried, late_blocks
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder import (
    Claims,
    Decoder,
    Feed,
    Feeder,
    Kept,
    OpenDecoder,
    QuickSoundBank,
)
from ritmelli.audio.growing import Growing, streaming
from ritmelli.audio.live_input import OpenLive
from ritmelli.audio.loudness.meter import gain_db
from ritmelli.audio.messages import (
    BLOCK,
    RATE,
    AudioCommand,
    AudioEvent,
    CancelTransition,
    CutVoice,
    DryOut,
    HandedOver,
    Loop,
    QuickSoundDone,
    QuickSoundPlay,
    RingFailed,
    ShareVoice,
    SpliceDone,
    StartTransition,
    TransitionLate,
)
from ritmelli.audio.ring import Chain, Lap, Ring, Sharing, loop
from ritmelli.audio.transition.journal import line, write
from ritmelli.audio.transition.levels import second
from ritmelli.audio.transition.planner import VOLUME, Planned, plan
from ritmelli.audio.tuning import (
    AHEAD,
    DECAY,
    DUCK_BACK_DB_S,
    GAIN_RAMP_DB_S,
    LAP_BUCKETS,
    LATE_PER_HOUR,
    LIMIT_AHEAD,
    LIMIT_RELEASE_S,
    M1_LOG_BYTES,
    NEXT_AHEAD,
    NEXT_MIN,
    NEXT_SOON_S,
    PUMP_HZ,
    QUICK_SOUND_CACHE,
    QUICK_SOUND_CACHE_MB,
    QUICK_SOUND_MAX,
    SPLICE_BLOCKS,
    STREAM_AHEAD,
    TONE_DB,
    TONE_HZ,
    TONE_RAMP_S,
    TONE_S,
    WAVE_LATE_S,
)
from ritmelli.audio.waveform import Done, NoWaveform, Waveforms, columns

BLOCKS_AN_HOUR = 3600 * RATE // BLOCK

type Prepare = tuple[
    Feed, tuple[float | None, float | None], Callable[[Planned | Plan], None]
]


def _version(file: str) -> str:
    try:
        now = Path(file).stat()
    except OSError:
        return ""
    return f"{now.st_mtime_ns} {now.st_size} {file}"


def _ready(into: Kept | None) -> dict[str, float]:
    if into is not None and into.ended:
        return {"ready_whole": True}
    blocks = 0 if into is None else len(into.blocks)
    return {"ready_whole": False, "ready_seconds": blocks * BLOCK / RATE}


class Metered(Mixer):
    def __init__(
        self,
        decks: Sequence[Deck],
        levels: Levels,
        slots: Slots,
        publish: Callable[[], None],
    ) -> None:
        self.inbox, self.outbox = deque[AudioCommand](), deque[AudioEvent]()
        on_top = (int(QUICK_SOUND_MAX), TONE_S, TONE_HZ, TONE_DB, TONE_RAMP_S)
        super().__init__(
            decks,
            Splice(int(SPLICE_BLOCKS)),
            levels,
            self.inbox,
            self.outbox,
            slots,
            GAIN_RAMP_DB_S,
            int(LIMIT_AHEAD),
            LIMIT_RELEASE_S,
            *on_top,
            DUCK_BACK_DB_S,
        )
        self._publish = publish
        self.blocks_played = 0
        self.planning = False

    def render(self) -> Out:
        out = super().render()
        if self.state() in PLAYING:
            self.blocks_played += 1
        self._publish()
        return out

    @property
    def auto_gain(self) -> bool:
        return self._auto_gain

    def loaded(self, deck: int) -> Loaded | None:
        return self._loaded[deck]

    def state(self) -> str:
        loaded = self._loaded[self.on_air]
        if loaded is None or loaded.over:
            return "silent"
        if loaded.paused:
            return "paused"
        if not loaded.started:
            return "loading"
        if self._splicing is not None:
            return "overlap"
        return "planning" if self.planning else "playing"


class Hour:
    def __init__(self) -> None:
        self._late = 0
        self._ends = BLOCKS_AN_HOUR

    def add(self, dry_out: DryOut) -> None:
        self._late += late_blocks(dry_out)

    def ended(self, blocks_played: int) -> dict[str, object] | None:
        if blocks_played < self._ends:
            return None
        self._ends += BLOCKS_AN_HOUR
        late, self._late = self._late, 0
        return {"kind": "hour", "late": late, "over": late > LATE_PER_HOUR}


class Sound:
    downbeat: Downbeat | None = None

    def __init__(
        self,
        open_ring: Callable[[], tuple[Ring, Callable[[], None]] | None],
        chain_of: Callable[[bytes], Chain | str],
        open_decoder: OpenDecoder,
        open_waveform: Callable[[str], Decoder],
        waveform_rate: int,
        enter_realtime: Callable[[], Callable[[], None]],
        on_event: Callable[[AudioEvent], None],
        m1_log: Path | None,
        journal: Path | None,
        open_live: OpenLive = lambda: None,
    ) -> None:
        decks = self._decks = (Deck(int(STREAM_AHEAD)), Deck(int(STREAM_AHEAD)))
        self._claims, self._open_decoder = Claims(), open_decoder
        self._on_deck: list[Feed | None] = [None, None]
        self._holding = Lock()
        measures = self._measures = dict[str, tuple[float, bool]]()
        waves = self._waves = Waveforms()
        self._feeders = [
            Feeder(deck, self._claimed, int(AHEAD), int(STREAM_AHEAD), measures, waves)
            for deck in decks
        ]
        levels = self._levels = Levels(DECAY)
        laps = self.laps = Laps(int(LAP_BUCKETS))
        headroom = self._headroom = Headroom(RATE)
        bank = self.bank = QuickSoundBank(
            self._claimed,
            self._claims,
            int(QUICK_SOUND_CACHE),
            int(QUICK_SOUND_CACHE_MB),
        )
        mixer = self._mixer = Metered(decks, levels, bank.slots, self._publish)
        outbox = self._outbox = mixer.outbox
        self._lap = Lap(
            open_ring,
            mixer,
            levels,
            laps,
            headroom,
            outbox,
            mixer.state,
            chain_of,
            open_live,
        )
        self._meter: Meter | None = None
        self._enter_realtime, self._on_event = enter_realtime, on_event
        self._m1_log, self._told, self._stopped = m1_log, False, Event()
        self._journal, self._journal_told = journal, False
        self._hour = Hour()
        self._dried = Dried()
        self._open_waveform, self._waveform_rate = open_waveform, waveform_rate
        self._asked = OrderedDict[tuple[str, bool], list[tuple[float, Done]]]()
        self._asking = Condition()
        self._file_waves = Waveforms()
        self._drawing: Decoder | None = None
        self._drawn, self._told_missing = Counter[bool](), 0
        self._planning = Condition()
        self._preparing: Prepare | None = None
        self._answered: Prepare | None = None
        self._next: tuple[int, Prepare] | None = None
        self._taken: dict[int, float] = {}
        self._armed: StartTransition | None = None
        self._threads = [
            Thread(target=body, name=f"ritmelli-{name}", daemon=True)
            for name, body in (
                ("sound", self._play),
                ("feeder-0", partial(self._feeders[0].run, self._running)),
                ("feeder-1", partial(self._feeders[1].run, self._running)),
                ("pump", self._pump),
                ("waveform", self._draw),
                ("planner", self._plan),
            )
        ]

    def start(self) -> None:
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        for feeder in self._feeders:
            feeder.halt()
        with self._asking:
            self._stopped.set()
            waiting = [done for asks in self._asked.values() for _, done in asks]
            self._asked.clear()
            self._asking.notify()
        with self._planning:
            self._planning.notify()
        drawing = self._drawing
        if drawing is not None:
            drawing.close()
        for done in waiting:
            done(None, "stopped")
        for thread in self._threads:
            thread.join(1.0)
        for slot in [*self.bank.slots]:
            self.bank.release(slot)
        with contextlib.suppress(IndexError):
            for event in iter(self._outbox.popleft, None):
                if isinstance(event, DryOut):
                    self._dried.add(event)
        self._dried.tell(math.inf)

    def send(self, command: AudioCommand) -> None:
        lap = self._lap
        on, muted, closings = lap.sharing
        if isinstance(command, CutVoice):
            lap.sharing = Sharing(on, command.on, closings + command.on)
        if isinstance(command, ShareVoice):
            lap.sharing = Sharing(command.on, muted, closings + (not command.on))
        else:
            self._mixer.inbox.append(command)

    def feed(self, deck: int, feed: Feed) -> None:
        self._deck_holds(deck, feed)
        self._feeders[deck].ask(feed)

    def halt(self, deck: int) -> None:
        self._deck_holds(deck, None)
        self._feeders[deck].halt()

    def swap(self, deck: int, feed: Feed, before: float) -> None:
        self._deck_holds(deck, feed)
        self._feeders[deck].swap(feed, before)

    def set_repeat(self, deck: int, on: bool) -> None:
        self._feeders[deck].set_repeat(on)
        self.send(Loop(on))

    def use(self, device: Device, target: int) -> None:
        self._lap.port = (device, target)

    def meter(self) -> Meter | None:
        return self._meter

    def waveform(self, stream: str, done: Done, kept: bool, until: float) -> None:
        version = "" if kept else _version(stream)
        with self._asking:
            drawn = self._file_waves.get(version)
            if drawn is None:
                self._asked.setdefault((stream, kept), []).append((until, done))
                self._asking.notify()
            else:
                self._drawn[False] += 1
        if drawn is not None:
            done(drawn, "")

    def quick_sound(self, token: int, stream: str, seconds: float) -> None:
        self.bank.load(token, stream, seconds)
        self.send(QuickSoundPlay(token, token))

    def prepare(
        self,
        feed: Feed,
        lufs: tuple[float | None, float | None],
        done: Callable[[Planned | Plan], None],
    ) -> None:
        with self._planning:
            self._preparing = (feed, lufs, done)
            self._planning.notify()

    def arm(self, start: StartTransition) -> None:
        self._armed = start
        self._feeders[start.in_deck].cue(start.in_generation, start.in_seconds)
        self.send(start)

    def play_prepared(self, deck: int, generation: int, before: float) -> bool:
        feeder = self._feeders[deck]
        kept = feeder.kept()
        if kept is None or kept.generation != generation:
            return False
        self._taken, self._next = {generation: before}, None
        feeder.cue(generation, kept.seconds)
        self.halt(1 - deck)
        return True

    def drop(self) -> None:
        self._preparing = None
        armed = self._armed
        if armed is not None:
            self.send(CancelTransition(armed.token))
        elif (planned := self._next) is not None:
            self._let_go(*planned)

    def _let_go(self, deck: int, prepare: Prepare) -> None:
        if prepare[0].generation not in self._taken:
            self.halt(deck)

    def remember(self, key: str, lufs: float) -> None:
        self._measures[key] = (lufs, True)

    def measured_whole(self, key: str) -> bool:
        return key in self._measures and self._measures[key][1]

    def _claimed(self, stream: str, seconds: float) -> Decoder:
        return self._claims.track(stream, self._open_decoder(stream, seconds))

    def _deck_holds(self, deck: int, feed: Feed | None) -> None:
        with self._holding:
            if feed is not None:
                self._claims.hold(feed.stream)
            previous = self._on_deck[deck]
            if previous is not None:
                self._claims.drop(previous.stream)
            self._on_deck[deck] = feed

    def _hold_download(self, key: str) -> str | None:
        with self._holding:
            for feed in self._on_deck:
                if feed is None or not feed.keep_waveform or feed.tag != key:
                    continue
                stream = feed.stream
                if not streaming(stream) or (
                    isinstance(stream, Growing) and stream.finished
                ):
                    break
            else:
                return None
            self._claims.hold(stream)
            return stream

    def _running(self) -> bool:
        return not self._stopped.is_set()

    def _oldest(self) -> tuple[tuple[str, bool], list[tuple[float, Done]]] | None:
        with self._asking:
            self._asking.wait_for(lambda: self._asked or self._stopped.is_set())
            if not self._asked:
                return None
            asked, asks = self._asked.popitem(last=False)
            if any(time.monotonic() < until for until, _ in asks):
                self._asked[asked] = asks
                return asked, []
            return asked, asks

    def _draw(self) -> None:
        for asked, late in iter(self._oldest, None):
            for _, done in late:
                done(None, "timeout")
            if not late:
                self._answer(*asked)

    def _answer(self, stream: str, kept: bool) -> None:
        try:
            found, reason = self._found(stream, kept), ""
        except Exception as error:
            found, reason = None, str(error)
            if self._running() and not isinstance(error, NoWaveform):
                diagnostics.fault(error, "waveform")
        if not self._running():
            found, reason = None, "stopped"
        with self._asking:
            asks = self._asked.pop((stream, kept), [])
            if found is not None:
                of_a_stream = kept and not self._waves.whole(stream)
                self._drawn[of_a_stream] += len(asks)
        for _, done in asks:
            done(found, reason)

    def _found(self, stream: str, kept: bool) -> NDArray[np.uint8]:
        if not kept:
            version, drawn = _version(stream), self._decoded(stream)
            if version:
                self._file_waves.finish(version, drawn)
            return drawn
        if not self._waves.whole(stream) and (file := self._hold_download(stream)):
            try:
                with contextlib.suppress(OSError, RuntimeError):
                    drawn = self._decoded(file)
                    if len(drawn):
                        self._waves.finish(stream, drawn)
            finally:
                self._claims.drop(file)
        wave = self._waves.get(stream)
        if wave is not None:
            return wave
        self._tell_missing(stream)
        raise NoWaveform("no waveform of the stream was kept")

    def _tell_missing(self, key: str) -> None:
        feed = self._on_deck[self._mixer.on_air]
        if feed is None or feed.tag != key or feed.generation == self._told_missing:
            return
        before, over = self._generation_on_air(), self._mixer.state() == "silent"
        played, after = self._mixer.seconds - feed.seconds, self._generation_on_air()
        if not before == after == feed.generation or over or played < WAVE_LATE_S:
            return
        self._told_missing = feed.generation
        diagnostics.health(
            "playback.no_waveform",
            opens=True,
            played_seconds=played,
            streaming=streaming(feed.stream),
            kept=self._waves.count(),
            kept_under_stream=self._waves.get(feed.stream) is not None,
            drawn_streams=self._drawn[True],
            drawn_files=self._drawn[False],
        )

    def _generation_on_air(self) -> int:
        return self._decks[self._mixer.on_air].generation

    def _decoded(self, stream: str) -> NDArray[np.uint8]:
        rate = self._waveform_rate
        decoder = self._claims.track(stream, self._open_waveform(stream))
        self._drawing = decoder
        pieces = [np.zeros((0, 3), np.uint8)]
        try:
            while self._running() and (block := decoder.read(rate)) is not None:
                pieces.append(columns(block.mean(axis=1), rate))
        finally:
            decoder.close()
        return np.concatenate(pieces)

    def _plan(self) -> None:
        for prepare, out, into in iter(self._begun, None):
            on_air, ready = self._mixer.loaded(out), _ready(None)
            with self._planning:
                while (both := self._both(out, into)) is None and self._wanted(prepare):
                    ready = _ready(self._feeders[into].kept())
                    self._planning.wait(BLOCK / RATE)
            if both is None:
                if self._running() and on_air and on_air.over and not on_air.cut:
                    diagnostics.reason("transition.next_not_ready", **ready)
                self._let_go(into, prepare)
                continue
            began = time.perf_counter()
            try:
                planned = self._planned(prepare, self._feeders[out], *both)
            except Exception as error:
                traceback.print_exc()
                diagnostics.fault(error, "planner")
                planned = replace(VOLUME, reason="failed")
            took = time.perf_counter() - began
            if self._preparing is prepare:
                self._answered, self._next = prepare, (into, prepare)
                self._tell(planned, *both)
                prepare[2](planned)
            else:
                self._let_go(into, prepare)
            if self._journal is not None:
                try:
                    said = line(both[0], planned, took, self._mixer.seconds)
                    self._write_journal(self._journal, said)
                except Exception as error:
                    traceback.print_exc()
                    diagnostics.fault(error, "planner")

    def _tell(self, planned: Planned | Plan, out: Kept, into: Kept) -> None:
        match planned:
            case Plan(reason=str() as why):
                code = f"transition.{why}"
            case Planned(plan=Plan(reason=str() as why)):
                code = f"transition.no_beat_{why}"
            case _:
                return
        near_end = self._left(out) < NEXT_SOON_S
        diagnostics.reason(code, near_end=near_end, **_ready(into))

    def _begun(self) -> tuple[Prepare, int, int] | None:
        self._mixer.planning = False
        with self._planning:
            prepare: Prepare | None = None
            while prepare is None:
                self._planning.wait_for(self._startable)
                if not self._running():
                    return None
                prepare = self._preparing
            out = self._mixer.on_air
            into = 1 - out
            self._deck_holds(into, prepare[0])
            self._feeders[into].prepare(prepare[0], int(NEXT_AHEAD))
            self._feeders[out].keep(self._decks[out].generation)
            self._mixer.planning = True
            return prepare, out, into

    def _startable(self) -> bool:
        free = self._preparing not in (None, self._answered) and self._armed is None
        return free or not self._running()

    def _wanted(self, prepare: Prepare) -> bool:
        return self._running() and self._preparing is prepare

    def _both(self, out: int, into: int) -> tuple[Kept, Kept] | None:
        a, b, taken = self._feeders[out].kept(), self._feeders[into].kept(), self._taken
        if a and a.ended and second(a, len(a.blocks)) < taken.get(a.generation, 0.0):
            self._decks[out].cut_generation = a.generation
            return None
        return (
            (a, b)
            if a is not None and a.ended and b is not None and self._enough(a, b)
            else None
        )

    def _left(self, out: Kept) -> float:
        return second(out, len(out.blocks)) - self._mixer.seconds

    def _enough(self, out: Kept, into: Kept) -> bool:
        soon = self._left(out) < NEXT_SOON_S and len(into.blocks) >= NEXT_MIN
        return into.ended or len(into.blocks) >= NEXT_AHEAD or soon

    def _planned(
        self, prepare: Prepare, feeder: Feeder, out: Kept, into: Kept
    ) -> Planned | Plan:
        out_db, in_db = map(self._db, prepare[1], (out, into))
        splice, generation = self._mixer.splice, prepare[0].generation
        now, bend = (
            (lambda: self._mixer.seconds),
            partial(self._bend, prepare, feeder, out.generation),
        )
        return plan(
            out, out_db, into, in_db, splice, generation, now, bend, self.downbeat
        )

    def _bend(
        self,
        prepare: Prepare,
        feeder: Feeder,
        generation: int,
        first: int,
        blocks: Sequence[NDArray[np.float32]],
        seconds: Sequence[float],
    ) -> bool:
        wanted = self._wanted(prepare)
        return wanted and feeder.bend(generation, first, blocks, seconds)

    def _db(self, lufs: float | None, kept: Kept) -> float:
        measured = kept.lufs if lufs is None else lufs
        if measured is None or not self._mixer.auto_gain:
            return 0.0
        return gain_db(measured)

    def _follow(self, event: AudioEvent) -> None:
        with self._planning:
            match event, self._armed:
                case HandedOver(), StartTransition():
                    self._next = None
                case SpliceDone() | TransitionLate(), StartTransition():
                    if isinstance(event, TransitionLate):
                        diagnostics.reason("transition.too_late")
                    self.halt(1 - self._mixer.on_air)
                    self._armed = None
                    self._planning.notify()
                case _:
                    pass

    def _play(self) -> None:
        undo = self._enter_realtime()
        try:
            loop(self._lap, self._running)
        finally:
            undo()

    def _publish(self) -> None:
        now, lap, headroom = self._levels.now, self._lap, self._headroom
        heard = (now["track"], now["mic"], now["out"])
        ring = (lap.ring, lap.readers, headroom.min_ms, headroom.dry_outs)
        mixer = self._mixer
        timed = (mixer.frame, mixer.seconds, mixer.aired, mixer.out_seconds)
        self._meter = Meter(*timed, *heard, *ring, self.laps.max_ms)

    def _pump(self) -> None:
        while not self._stopped.wait(1 / PUMP_HZ):
            lap_began = self._lap.began
            while self._outbox:
                event = self._outbox.popleft()
                if isinstance(event, QuickSoundDone):
                    self.bank.release(event.slot)
                if isinstance(event, DryOut):
                    self._dried.add(event)
                    self._hour.add(event)
                if isinstance(event, RingFailed):
                    diagnostics.kept(event.fault | {"opens": False})
                if self._m1_log is not None and isinstance(event, DryOut | RingFailed):
                    said = asdict(event)
                    said.pop("fault", None)
                    self._log(self._m1_log, {"event": type(event).__name__, **said})
                self._on_event(event)
                self._follow(event)
            for released in self._claims.released():
                self._on_event(released)
            self._dried.tell(lap_began)
            hour = self._hour.ended(self._mixer.blocks_played)
            if hour is not None and self._m1_log is not None:
                self._log(self._m1_log, hour)

    def _log(self, path: Path, line: dict[str, object]) -> None:
        try:
            if path.exists() and path.stat().st_size > M1_LOG_BYTES:
                path.replace(f"{path}.previous")
            with path.open("a", encoding="utf-8") as log:
                log.write(json.dumps({"time": time.time(), **line}) + "\n")
        except OSError as error:
            if not self._told:
                self._told = True
                print(f"the m1 log failed: {error}", file=sys.stderr)

    def _write_journal(self, journal: Path, said: dict[str, object]) -> None:
        try:
            write(journal, time.time(), said)
        except OSError as error:
            if not self._journal_told:
                self._journal_told = True
                print(
                    f"the journal of transitions failed: {str(error)!a}",
                    file=sys.stderr,
                )
