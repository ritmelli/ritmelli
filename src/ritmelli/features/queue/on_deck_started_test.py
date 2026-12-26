from ritmelli.audio.effects import DeckStarted, LoadDeck, PauseDeck
from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.library.state import DeckHeard
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_deck_started import deck_started
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State

ONE = Track("mock:one", "One")
NOW = NowPlaying("mock:one", "One")
CHANGED = DeckChanged(moved=True)
ASKED = SimilarAsked(new_track=True, track=ONE.ref)


def test_the_started_deck_plays_from_the_anchor_of_the_event() -> None:
    event = DeckStarted(
        LoadDeck("memory:mock:one", 30.0, False, None, lane="deck.load"), 7, 30.0
    )
    loading = PlaybackState(ONE, "loading", anchor=Anchor(0, 30.0), starting=True)
    playing = PlaybackState(ONE, "playing", anchor=Anchor(7, 30.0))
    heard = DeckHeard("mock:one", 30.0, True)
    assert deck_started(State().put(loading), event) == Outcome(
        State().put(playing), events=(heard, CHANGED, ASKED), result=NOW
    )


def test_a_record_paused_while_it_loaded_is_paused_once_it_starts() -> None:
    event = DeckStarted(
        LoadDeck("memory:mock:one", 42.0, False, None, lane="deck.load"), 7, 42.0
    )
    held = PlaybackState(ONE, "paused", anchor=Anchor(0, 42.0), starting=True)
    paused = PlaybackState(ONE, "paused", anchor=Anchor(7, 42.0))
    assert deck_started(State().put(held), event) == Outcome(
        State().put(paused),
        effects=(PauseDeck(),),
        events=(CHANGED, ASKED),
        result=NOW,
    )


def test_a_started_link_tells_the_autoplay_the_video_its_site_gives() -> None:
    video = "youtube:1234567890"
    load = LoadDeck("https://a.example/s", 0.0, False, None, video, lane="deck.load")
    loading = PlaybackState(ONE, "loading", anchor=Anchor(0, 0.0), starting=True)
    started = deck_started(State().put(loading), DeckStarted(load, 7, 0.0))
    asked = SimilarAsked(new_track=True, track=ONE.ref, video=video)
    assert started.events[-1] == asked


def test_a_start_ends_the_wait_and_a_recommendation_is_then_the_last_similar() -> None:
    entry = Entry("q1", "youtube:similar0001", "Similar", similar=True)
    loads = State().put(PlaybackState(track_of(State(), entry), "loading"))
    start = DeckStarted(LoadDeck("memory:x", 0.0, False, None), 7, 0.0)
    tried = loads.put(QueueState(waiting=Waiting(ONE, 30.0, entry=entry)))
    played = deck_started(tried, start).state
    assert played[QueueState] == QueueState()
    assert played[AutoplayState].last_similar == entry.ref
    song = Track("youtube:dropped0001", "Dropped")
    waited = QueueState(retrying=song.ref, waiting=Waiting(song, 30.0, 1))
    back = deck_started(loads.put(PlaybackState(song)).put(waited), start).state
    assert back[QueueState] == QueueState(retrying=song.ref)
    assert AutoplayState not in back.slices


def test_a_start_with_no_track_on_the_deck_names_no_track() -> None:
    load = LoadDeck("memory:mock:one", 0.0, False, None, lane="deck.load")
    started = deck_started(State(), DeckStarted(load, 7, 0.0))
    assert started == Outcome(State(), events=(SimilarAsked(new_track=True),))
