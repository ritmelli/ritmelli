import pytest

from ritmelli.audio import run
from ritmelli.audio.effects import (
    DeckEnded,
    DeckPaused,
    DeckResumed,
    DeckStarted,
    GainAimed,
    LoadDeck,
    LoudnessMeasured,
    PauseDeck,
    ResumeDeck,
    SeekDeck,
    SetAutoLevel,
)
from ritmelli.audio.feeder import Feed
from ritmelli.audio.messages import (
    BLOCK,
    RATE,
    AutoGain,
    DeckGain,
    Load,
    Loop,
    Measured,
    Started,
)
from ritmelli.audio.run_deck_cases_test import Bench
from ritmelli.audio.run_test import attached
from ritmelli.audio.run_test import detached as detached

QUIET = LoadDeck("https://quiet", 0.0, False, -20.0)
LOUD = LoadDeck("https://loud", 0.0, False, -5.0)
NEW = LoadDeck("https://new", 0.0, False, None, "youtube:1234567890")


def test_a_known_loudness_aims_the_deck_and_a_stream_with_none_is_measured() -> None:
    sound, posted = attached()
    run.load_deck(QUIET, posted.append)
    run.load_deck(NEW, posted.append)
    assert sound.calls == [
        Feed(
            generation=1,
            stream="https://quiet",
            seconds=0.0,
            measure=False,
            repeat=False,
        ),
        Load(token=1, deck=0, generation=1, seconds=0.0),
        Loop(on=False),
        DeckGain(deck=0, db=9.0),
        Feed(
            generation=2,
            stream="https://new",
            seconds=0.0,
            measure=True,
            repeat=False,
            tag=NEW.tag,
        ),
        Load(token=2, deck=0, generation=2, seconds=0.0),
        Loop(on=False),
    ]


def test_set_auto_level_sends_each_value_from_each_state() -> None:
    sound, posted = attached()
    for on in (True, False, False, True, True):
        run.set_auto_level(SetAutoLevel(on), posted.append)
    assert sound.calls == [
        AutoGain(on=True),
        AutoGain(on=False),
        AutoGain(on=False),
        AutoGain(on=True),
        AutoGain(on=True),
    ]


def test_a_late_measure_of_the_first_track_moves_neither_gain_nor_events() -> None:
    bench = Bench()
    run.load_deck(QUIET, bench.posted.append)
    bench.turn()
    quiet = bench.turn(0.25)
    run.load_deck(LOUD, bench.posted.append)
    bench.turn()
    loud = bench.turn(0.25)
    bench.parts.deck.measured(1, -30.0, 9.0, False)
    run.on_event(Measured(token=1, lufs=-20.5, whole=True))
    late = bench.turn(0.25)
    bench.parts.deck.measured(2, -5.5, -5.5, True)
    bench.turn(0.25)
    lifted, lowered = 0.25 * 10 ** (9 / 20), 0.25 * 10 ** (-6 / 20)
    assert (quiet, loud, late) == pytest.approx((lifted, lowered, lowered))
    assert bench.posted == [
        DeckStarted(QUIET, BLOCK, 0.0),
        GainAimed(QUIET, 9.0),
        DeckStarted(LOUD, 3 * BLOCK, 0.0),
        GainAimed(LOUD, -6.0),
        LoudnessMeasured(LOUD, -5.5),
        GainAimed(LOUD, -5.5),
    ]


def test_a_whole_measure_in_the_block_of_the_end_comes_out_before_the_end() -> None:
    bench = Bench()
    run.load_deck(NEW, bench.posted.append)
    bench.turn()
    bench.turn(0.25)
    bench.parts.deck.measured(1, -14.0, 3.0, True)
    bench.parts.deck.end(1, BLOCK)
    bench.turn()
    assert bench.posted == [
        DeckStarted(NEW, BLOCK, 0.0),
        LoudnessMeasured(NEW, -14.0),
        GainAimed(NEW, 3.0),
        DeckEnded(NEW, 2 * BLOCK, BLOCK / RATE),
    ]


def test_a_measure_before_the_start_comes_after_it_and_one_after_it_at_once() -> None:
    bench = Bench()
    run.load_deck(QUIET, bench.posted.append)
    bench.turn()
    bench.turn(0.25)
    run.load_deck(NEW, bench.posted.append)
    run.pause_deck(paused := PauseDeck(), bench.posted.append)
    bench.turn()
    bench.parts.deck.measured(2, -14.0, 3.0, False)
    bench.turn(0.25)
    run.resume_deck(resumed := ResumeDeck(), bench.posted.append)
    bench.turn()
    bench.parts.deck.measured(2, -12.0, 1.0, False)
    bench.turn(0.25)
    assert bench.posted == [
        DeckStarted(QUIET, BLOCK, 0.0),
        GainAimed(QUIET, 9.0),
        DeckPaused(paused, 2 * BLOCK, 0.0),
        DeckStarted(NEW, 3 * BLOCK, 0.0),
        GainAimed(NEW, 3.0),
        DeckResumed(resumed, 4 * BLOCK, 0.0),
        GainAimed(NEW, 1.0),
    ]


def test_a_seek_measures_as_its_load_did_until_the_load_is_measured_whole() -> None:
    sound, posted = attached()
    run.load_deck(NEW, posted.append)
    run.seek_deck(SeekDeck(60.0), posted.append)
    run.on_event(Measured(token=1, lufs=-13.0, whole=False))
    run.on_event(Measured(token=1, lufs=-14.0, whole=True))
    run.on_event(Measured(token=1, lufs=-40.0, whole=False))
    run.on_event(Started(token=1, frame=0, seconds=0.0))
    run.seek_deck(SeekDeck(80.0), posted.append)
    run.load_deck(NEW, posted.append)
    run.seek_deck(SeekDeck(100.0), posted.append)
    fed = [
        (feed.seconds, feed.measure) for feed in sound.calls if isinstance(feed, Feed)
    ]
    assert fed == [(0.0, True), (60.0, True), (80.0, False), (0.0, True), (100.0, True)]
    assert posted == [
        DeckStarted(NEW, 0, 0.0),
        LoudnessMeasured(NEW, -14.0),
        GainAimed(NEW, 3.0),
    ]
