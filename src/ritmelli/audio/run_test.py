from collections.abc import Callable
from dataclasses import replace

import pytest

from ritmelli.audio import run
from ritmelli.audio.core.meters import Meter
from ritmelli.audio.effects import (
    DeckFailed,
    DeckStarted,
    LoadDeck,
    Plan,
    SetMusicGain,
    StopDeck,
)
from ritmelli.audio.feeder import Feed
from ritmelli.audio.growing import Growing, Temporary
from ritmelli.audio.messages import (
    AudioCommand,
    Ended,
    Failed,
    Load,
    Loop,
    MusicGain,
    Started,
    StartTransition,
    Unload,
)
from ritmelli.audio.transition.planner import Planned
from ritmelli.audio.waveform import Done
from ritmelli.kernel import Event

NOW = Meter(480, 1.5, 0, 0.0, 0.1, 0.0, 0.1, True, 1, 20.0, 0, 3.0)
A = LoadDeck("a.webm", 1.5, True, None)
B = LoadDeck("b.webm", 0.0, False, None)


class Recorded:
    def __init__(self) -> None:
        self.calls: list[object] = []
        self.decks: list[int] = []
        self.now: Meter | None = NOW
        self.dones: list[Callable[[Planned | Plan], None]] = []
        self.asked: list[tuple[str, Callable[[float | None], None]]] = []
        self.killed: list[str] = []
        self.remembered: dict[str, float] = {}

    def send(self, command: AudioCommand) -> None:
        self.calls.append(command)

    def measure(
        self, stream: str, done: Callable[[float | None], None]
    ) -> Callable[[], None]:
        self.asked.append((stream, done))
        return lambda: self.killed.append(stream)

    def feed(self, deck: int, feed: Feed) -> None:
        self.decks.append(deck)
        self.calls.append(feed)

    def halt(self, deck: int) -> None:
        self.decks.append(deck)
        self.calls.append("halt")

    def swap(self, deck: int, feed: Feed, before: float) -> None:
        self.decks.append(deck)
        self.calls.append((feed, before))

    def waveform(self, stream: str, done: Done, kept: bool, until: float) -> None:
        self.calls.append((stream, kept))

    def meter(self) -> Meter | None:
        return self.now

    def set_repeat(self, deck: int, on: bool) -> None:
        self.decks.append(deck)
        self.calls.append(f"repeat {on}")

    def quick_sound(self, token: int, stream: str, seconds: float) -> None:
        self.calls.append((token, stream, seconds))

    def prepare(
        self,
        feed: Feed,
        lufs: tuple[float | None, float | None],
        done: Callable[[Planned | Plan], None],
    ) -> None:
        self.calls.append((feed, lufs))
        self.dones.append(done)

    def arm(self, start: StartTransition) -> None:
        self.calls.append(start)

    def drop(self) -> None:
        self.calls.append("drop")

    def remember(self, key: str, lufs: float) -> None:
        self.remembered[key] = lufs

    def measured_whole(self, key: str) -> bool:
        return key in self.remembered


@pytest.fixture(autouse=True)
def detached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run, "_attached", None)


def attached() -> tuple[Recorded, list[Event]]:
    sound, posted = Recorded(), list[Event]()
    run.attach(sound, posted.append, sound.measure)
    return sound, posted


def test_a_load_feeds_its_new_generation_then_loads_it_and_sets_its_repeat() -> None:
    sound, posted = attached()
    run.set_music_gain(SetMusicGain(0.4), posted.append)
    run.load_deck(A, posted.append)
    run.load_deck(replace(B, paused=True, retry_before=165.0), posted.append)
    assert sound.calls == [
        MusicGain(level=0.4),
        Feed(generation=1, stream="a.webm", seconds=1.5, measure=False, repeat=True),
        Load(token=1, deck=0, generation=1, seconds=1.5),
        Loop(on=True),
        Feed(2, "b.webm", 0.0, False, False, retry_before=165.0),
        Load(token=2, deck=0, generation=2, seconds=0.0, paused=True),
        Loop(on=False),
    ]


def test_started_comes_back_as_deck_started_of_the_same_load() -> None:
    _, posted = attached()
    run.load_deck(A, posted.append)
    run.on_event(Started(token=1, frame=960, seconds=1.5))
    (event,) = posted
    assert isinstance(event, DeckStarted)
    assert event.of is A and (event.frame, event.seconds) == (960, 1.5)


def test_failed_comes_back_as_deck_failed_of_the_same_load() -> None:
    _, posted = attached()
    run.load_deck(A, posted.append)
    run.on_event(Failed(token=1, reason="the decoder gave no audio"))
    (event,) = posted
    assert isinstance(event, DeckFailed)
    assert event.of is A and event.reason == "the decoder gave no audio"
    file = Temporary("complete.webm")
    run.load_deck(complete := replace(B, stream=file), posted.append)
    run.on_event(Failed(2, "decode"))
    assert file.failed
    run.load_deck(complete, posted.append)
    run.on_event(Started(3, 0, 0.0))
    file.partial = Growing(file)
    run.load_deck(replace(B, stream=file.partial), posted.append)
    run.on_event(Failed(4, "decode"))
    assert file.partial.failed and not file.failed
    run.load_deck(complete, posted.append)
    run.on_event(Started(5, 0, 0.0))
    assert not file.failed and not file.partial.failed


def test_no_event_comes_back_for_a_token_no_load_holds() -> None:
    _, posted = attached()
    run.on_event(Started(token=1, frame=0, seconds=0.0))
    run.load_deck(A, posted.append)
    run.load_deck(B, posted.append)
    run.on_event(Started(token=1, frame=480, seconds=1.5))
    run.on_event(Failed(token=1, reason="late"))
    run.on_event(Ended(token=1, frame=480, seconds=1.5))
    run.stop_deck(StopDeck(), posted.append)
    run.on_event(Started(token=2, frame=960, seconds=0.0))
    assert posted == []


def test_a_stop_halts_the_feeder_and_unloads_the_deck_with_a_token_of_its_own() -> None:
    sound, posted = attached()
    run.load_deck(A, posted.append)
    run.stop_deck(StopDeck(), posted.append)
    assert sound.calls[3:] == ["halt", Unload(token=2, deck=0)]


def test_the_executors_raise_and_nothing_is_read_until_the_sound_attaches() -> None:
    posted: list[Event] = []
    with pytest.raises(RuntimeError) as raised:
        run.load_deck(A, posted.append)
    assert str(raised.value) == "the sound is not started"
    assert run.meter() is None
    attached()
    assert run.meter() == NOW
