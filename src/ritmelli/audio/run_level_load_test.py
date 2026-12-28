from collections.abc import Callable

import pytest

from ritmelli.audio import run
from ritmelli.audio.a_to_b_test import Told
from ritmelli.audio.effects import (
    DeckStarted,
    GainAimed,
    LoadDeck,
    LoudnessMeasured,
    PrepareTransition,
    SwapStream,
)
from ritmelli.audio.feeder import Feed
from ritmelli.audio.feeder_test import Tape, opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.loudness.meter_test import tone
from ritmelli.audio.loudness_level_test import Measures
from ritmelli.audio.messages import Measured, Started
from ritmelli.audio.run_level_test import NEW
from ritmelli.audio.run_test import B, Recorded, attached
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Realtime, drawer
from ritmelli.kernel import Event

STREAM = LoadDeck("https://a", 0.0, False, None)
NEXT = LoadDeck("b.wav", 0.0, False, -12.0)
VIDEO = "youtube:a"


def test_a_load_amid_the_measure_of_the_track_before_does_not_aim_the_new_one() -> None:
    posted: list[Event] = []

    def post(event: Event) -> None:
        posted.append(event)
        if isinstance(event, LoudnessMeasured):
            run.load_deck(B, posted.append)

    run.attach(Recorded(), post, lambda _stream, _done: lambda: None)
    run.load_deck(NEW, posted.append)
    run.on_event(Started(1, 0, 0.0))
    run.on_event(Measured(1, -30.0, True))
    run.on_event(Started(2, 0, 0.0))
    assert posted == [
        DeckStarted(NEW, 0, 0.0),
        LoudnessMeasured(NEW, -30.0),
        GainAimed(NEW, 9.0),
        DeckStarted(B, 0, 0.0),
    ]


def test_a_whole_measure_said_again_for_the_same_load_posts_nothing_new() -> None:
    posted: list[Event] = []
    run.attach(Recorded(), posted.append, lambda _stream, _done: lambda: None)
    run.load_deck(NEW, posted.append)
    run.on_event(Started(1, 0, 0.0))
    run.on_event(Measured(1, -30.0, True))
    run.on_event(Measured(1, -30.0, True))
    measured = [DeckStarted(NEW, 0, 0.0), LoudnessMeasured(NEW, -30.0)]
    assert posted == [*measured, GainAimed(NEW, 9.0)]


def test_a_stream_measured_whole_is_swapped_with_no_measure_and_planned_at_it() -> None:
    sound, posted = attached()
    run.load_deck(STREAM, posted.append)
    run.on_event(Measured(1, -14.0, True))
    run.swap_stream(SwapStream("a.webm", None), posted.append)
    run.prepare_transition(PrepareTransition(NEXT, None), posted.append)
    planned = (Feed(2, "b.wav", 0.0, False, False), (-14.0, -12.0))
    assert (sound.asked, sound.calls[-1]) == ([], planned)


def test_the_table_keeps_the_measure_of_a_file_by_its_video_even_off_air() -> None:
    sound, posted = attached()
    run.load_deck(B, posted.append)
    next_file = LoadDeck("n.webm", 0.0, False, None, "youtube:n")
    run.prepare_transition(PrepareTransition(next_file, None), posted.append)
    (_, on_air), (_, coming) = sound.asked
    on_air(-14.0)
    coming(-9.0)
    assert sound.remembered == {"youtube:n": -9.0}


def test_the_file_of_a_streamed_record_starts_at_its_guess_and_its_measure_is_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decks: list[Measures] = []

    def deck(capacity: int) -> Measures:
        decks.append(Measures(capacity))
        return decks[-1]

    files: list[Callable[[float | None], None]] = []

    def measure_file(
        _stream: str, done: Callable[[float | None], None]
    ) -> Callable[[], None]:
        files.append(done)
        return lambda: None

    monkeypatch.setattr("ritmelli.audio.sound.Deck", deck)
    stream = Tape(tone(9.0, 0.01), None)
    file, again = Tape(tone(1.0, 0.5), None), Tape(tone(1.0, 0.5), None)
    sound = Sound(
        lambda: None,
        no_dll,
        opener(stream, file, again),
        drawer(),
        12000,
        Realtime(),
        run.on_event,
        None,
        None,
    )
    told = Told()
    run.attach(sound, told, measure_file)
    sound.start()
    try:
        run.load_deck(LoadDeck("https://a", 2.0, False, None, VIDEO), told)
        assert stream.closed.wait(1)
        run.load_deck(LoadDeck("a.webm", 0.0, False, None, VIDEO), told)
        assert file.closed.wait(1)
        files[0](-14.0)
        assert decks[0].whole.wait(1)
        run.load_deck(LoadDeck("https://a?again", 0.0, False, None, VIDEO), told)
        assert again.closed.wait(1)
    finally:
        sound.stop()
    measures = [(lufs, gain, whole) for _, lufs, gain, whole in decks[0].measures]
    guess, whole = measures[1], (-14.0, 3.0, True)
    assert (guess[1:], measures[1:]) == ((9.0, False), [guess, guess, whole, whole])


def test_the_file_of_a_record_whose_stream_was_measured_whole_is_not_measured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decks: list[Measures] = []
    files: list[str] = []

    def deck(capacity: int) -> Measures:
        decks.append(Measures(capacity))
        return decks[-1]

    def measure_file(
        stream: str, _done: Callable[[float | None], None]
    ) -> Callable[[], None]:
        files.append(stream)
        return lambda: None

    monkeypatch.setattr("ritmelli.audio.sound.Deck", deck)
    stream, file = Tape(tone(1.0, 0.5), None), Tape(tone(1.0, 0.5), None)
    sound = Sound(
        lambda: None,
        no_dll,
        opener(stream, file),
        drawer(),
        12000,
        Realtime(),
        run.on_event,
        None,
        None,
    )
    told = Told()
    run.attach(sound, told, measure_file)
    sound.start()
    try:
        run.load_deck(LoadDeck("https://a", 0.0, False, None, VIDEO), told)
        assert decks[0].whole.wait(1)
        run.load_deck(LoadDeck("a.webm", 0.0, False, None, VIDEO), told)
        assert file.closed.wait(1)
    finally:
        sound.stop()
    measures = [(lufs, whole) for _, lufs, _, whole in decks[0].measures]
    assert (files, measures[1:]) == ([], [measures[0]])
