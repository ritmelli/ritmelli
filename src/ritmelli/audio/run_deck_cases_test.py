import threading
from collections.abc import Callable

from ritmelli.audio import run
from ritmelli.audio.core.mixer_test import Parts
from ritmelli.audio.effects import (
    ArmTransition,
    DeckEnded,
    DeckMoved,
    DeckPaused,
    DeckResumed,
    DeckStarted,
    LoadDeck,
    PauseDeck,
    Plan,
    PrepareTransition,
    RepeatDeck,
    ResumeDeck,
    SeekDeck,
    StopDeck,
)
from ritmelli.audio.feeder import Feed
from ritmelli.audio.feeder_test import Tape, music
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.messages import (
    BLOCK,
    RATE,
    AudioCommand,
    HandedOver,
    Loop,
    MusicGain,
    StartTransition,
)
from ritmelli.audio.run_deck_test import ofs
from ritmelli.audio.run_test import Recorded
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Realtime, drawer
from ritmelli.audio.transition.planner import VOLUME, Planned
from ritmelli.kernel import Event

A = LoadDeck("a.webm", 0.0, False, None)
STEP = BLOCK / RATE


class Bench(Recorded):
    def __init__(self) -> None:
        super().__init__()
        self.parts = Parts(MusicGain(1.0))
        self.posted: list[Event] = []
        run.attach(self, self.posted.append, self.measure)

    def send(self, command: AudioCommand) -> None:
        self.parts.inbox.append(command)

    def set_repeat(self, deck: int, on: bool) -> None:
        self.send(Loop(on))

    def turn(self, *values: float) -> float:
        self.parts.put(*values)
        heard = float(self.parts.mixer.render().game[-1, 0])
        while self.parts.outbox:
            run.on_event(self.parts.outbox.popleft())
        return heard

    def ended_once(self) -> None:
        run.load_deck(A, self.posted.append)
        self.turn()
        self.parts.deck.end(1, BLOCK)
        assert (self.turn(0.25), self.turn()) == (0.25, 0.0)


class HandsOverAtOnce(Sound):
    def prepare(
        self,
        feed: Feed,
        lufs: tuple[float | None, float | None],
        done: Callable[[Planned | Plan], None],
        before: float | None,
    ) -> None:
        done(Planned(900, 850, 700, 7.0, 3.0, VOLUME, 60.0))

    def arm(self, start: StartTransition) -> None:
        run.on_event(HandedOver(start.token, 0, 0.0, 0.0))


def test_pause_and_resume_with_no_track_answer_at_once_at_second_0() -> None:
    bench = Bench()
    pause, resume = PauseDeck(), ResumeDeck()
    run.pause_deck(pause, bench.posted.append)
    run.resume_deck(resume, bench.posted.append)
    bench.turn()
    assert bench.posted == [DeckPaused(pause, 0, 0.0), DeckResumed(resume, 0, 0.0)]


def test_a_seek_while_paused_moves_at_once_and_plays_only_on_resume() -> None:
    bench = Bench()
    run.load_deck(A, bench.posted.append)
    bench.turn()
    bench.turn(0.25)
    pause, seek, resume = PauseDeck(), SeekDeck(30.0), ResumeDeck()
    run.pause_deck(pause, bench.posted.append)
    run.seek_deck(seek, bench.posted.append)
    held = (bench.turn(), bench.turn(0.5))
    run.resume_deck(resume, bench.posted.append)
    assert (held, bench.turn()) == ((0.0, 0.0), 0.5)
    assert bench.posted == [
        DeckStarted(A, BLOCK, 0.0),
        DeckPaused(pause, 2 * BLOCK, STEP),
        DeckMoved(seek, 2 * BLOCK, 30.0),
        DeckResumed(resume, 4 * BLOCK, 30.0),
    ]


def test_a_seek_at_the_end_plays_and_each_end_is_a_deck_ended_of_the_load() -> None:
    bench = Bench()
    bench.ended_once()
    seek = SeekDeck(10.0)
    run.seek_deck(seek, bench.posted.append)
    bench.turn()
    bench.parts.deck.end(2, BLOCK)
    assert (bench.turn(0.5), bench.turn()) == (0.5, 0.0)
    assert bench.posted == [
        DeckStarted(A, BLOCK, 0.0),
        DeckEnded(A, 2 * BLOCK, STEP),
        DeckMoved(seek, 4 * BLOCK, 10.0),
        DeckEnded(A, 5 * BLOCK, 10.0 + STEP),
    ]
    assert ofs(bench.posted) == [id(A), id(A), id(seek), id(A)]


def test_a_seek_with_no_track_moves_at_once_at_second_0_and_feeds_nothing() -> None:
    bench = Bench()
    before, after = SeekDeck(42.0), SeekDeck(43.0)
    run.seek_deck(before, bench.posted.append)
    run.load_deck(A, bench.posted.append)
    run.stop_deck(StopDeck(), bench.posted.append)
    run.seek_deck(after, bench.posted.append)
    bench.turn()
    assert bench.posted == [DeckMoved(before, 0, 0.0), DeckMoved(after, 0, 0.0)]
    assert bench.calls == [Feed(2, "a.webm", 0.0, measure=False, repeat=False), "halt"]


def test_repeat_on_at_the_end_plays_nothing_and_the_seek_to_0_after_it_plays() -> None:
    bench = Bench()
    bench.ended_once()
    run.repeat_deck(RepeatDeck(True), bench.posted.append)
    bench.turn()
    silent = bench.turn(0.25)
    seek = SeekDeck(0.0)
    run.seek_deck(seek, bench.posted.append)
    bench.turn()
    assert (silent, bench.turn(0.5)) == (0.0, 0.5)
    assert bench.posted[2:] == [DeckMoved(seek, 6 * BLOCK, 0.0)]
    assert bench.calls[1:] == [Feed(2, "a.webm", 0.0, measure=False, repeat=True)]


def test_repeat_on_and_off_reach_the_feeder_and_the_mixer() -> None:
    ended, again = threading.Event(), threading.Event()
    opened: list[str] = []

    def post(event: Event) -> None:
        if isinstance(event, DeckEnded):
            ended.set()

    def tape(stream: str, seconds: float) -> Tape:
        opened.append(stream)
        if opened.count("a.webm") == 2:
            again.set()
        return Tape(music(0.5), None)

    sound = HandsOverAtOnce(
        lambda: None,
        no_dll,
        tape,
        drawer(),
        12000,
        Realtime(),
        run.on_event,
        None,
        None,
    )
    run.attach(sound, post, lambda _stream, _done: lambda: None)
    following = LoadDeck("c.webm", 0.0, False, -14.0)
    run.prepare_transition(PrepareTransition(following, None), post)
    run.arm_transition(ArmTransition("q1"), post)
    run.load_deck(LoadDeck("a.webm", 0.0, False, None), post)
    run.repeat_deck(RepeatDeck(True), post)
    sound.start()
    try:
        assert again.wait(1)
        run.load_deck(LoadDeck("b.webm", 0.0, True, None), post)
        run.repeat_deck(RepeatDeck(False), post)
        assert ended.wait(1)
    finally:
        sound.stop()
