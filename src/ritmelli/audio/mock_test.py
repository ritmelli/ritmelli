from ritmelli.audio.core.meters import Meter
from ritmelli.audio.effects import (
    DeckEnded,
    DeckFailed,
    DeckStarted,
    GainAimed,
    LoadDeck,
    SetMusicGain,
    StopDeck,
)
from ritmelli.audio.mock import (
    gains,
    load_deck,
    meter,
    set_music_gain,
    stop_deck,
    stops,
)
from ritmelli.kernel import Event


def test_the_mock_keeps_the_music_gain_and_emits_nothing() -> None:
    events: list[Event] = []
    set_music_gain(SetMusicGain(0.7), events.append)
    assert (gains, events) == ({"music": 0.7}, [])


def test_the_mock_starts_the_deck_with_its_gain_and_fails_a_broken_stream() -> None:
    one = LoadDeck("memory:mock:one", 12.5, False, -30.0)
    broken = LoadDeck("memory:mock:broken", 0.0, False, None, stream_duration=180)
    events: list[Event] = []
    load_deck(one, events.append)
    load_deck(broken, events.append)
    assert events == [
        DeckStarted(one, 0, 12.5),
        GainAimed(one, 9.0),
        DeckFailed(broken, "mock stream broken"),
    ]


def test_the_mock_keeps_each_stop_of_the_deck_and_emits_nothing() -> None:
    events: list[Event] = []
    stop_deck(StopDeck(lane="deck.load"), events.append)
    assert (stops, events) == ([StopDeck(lane="deck.load")], [])


def test_a_stream_that_ends_ends_at_once_unless_it_repeats() -> None:
    looped = LoadDeck("memory:mock:x:ends", 0.0, True, None)
    once = LoadDeck("memory:mock:x:ends", 30.0, False, None)
    events: list[Event] = []
    load_deck(looped, events.append)
    load_deck(once, events.append)
    assert events == [
        DeckStarted(looped, 0, 0.0),
        DeckStarted(once, 0, 30.0),
        DeckEnded(once, 0, 30.0),
    ]


def test_the_mock_meter_is_fixed_at_the_given_anchor() -> None:
    assert meter(480, 12.5) == Meter(
        frame=480,
        seconds=12.5,
        aired=480,
        out_seconds=0.0,
        track=0.0,
        mic=0.0,
        out=0.0,
        ring=True,
        readers=1,
        headroom_min_ms=None,
        dry_outs=0,
        lap_max_ms=0.0,
    )
