from ritmelli.audio.effects import AdoptDeck, RepeatDeck
from ritmelli.features.library.state import DeckHeard
from ritmelli.features.playback.ops.handed import handed
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Message, Outcome, State
from ritmelli.sources.effects import Resolve

ONE = Track("mock:one", "One", 240.0)
TWO = Track("mock:two", "Two", 200.0)
ADOPTED = AdoptDeck(lane="deck.load")
HEARD = DeckHeard("mock:two", 0.5, True)
NOW = NowPlaying("mock:two", "Two")
ON_AIR = PlaybackState(TWO, "playing", anchor=Anchor(9, 0.5))


def test_the_next_track_plays_with_no_load_and_no_error_and_is_heard() -> None:
    refused = Message("queue.play_failed", {}, "Could not play Three.")
    playing = PlaybackState(ONE, "playing", error=refused, anchor=Anchor(3, 235.0))
    retrying = QueueState(retrying="mock:three", retries=2)
    state = State().put(playing).put(retrying)
    assert handed(state, TWO, 9, 0.5, "youtube:1234567890") == Outcome(
        State().put(ON_AIR).put(QueueState()),
        effects=(AdoptDeck("youtube:1234567890", lane="deck.load"),),
        events=(HEARD,),
        result=NOW,
    )


def test_a_starved_track_going_out_lets_the_next_play_with_its_repeat_off() -> None:
    starved = PlaybackState(ONE, "loading", repeat=True, backup=(Resolve(ONE.ref),))
    repeating = State().put(starved)
    assert handed(repeating, TWO, 9, 0.5) == Outcome(
        State().put(ON_AIR),
        effects=(RepeatDeck(False), ADOPTED),
        events=(HEARD,),
        result=NOW,
    )


def test_a_pause_that_reached_the_sound_after_the_handover_holds_the_next() -> None:
    paused = State().put(PlaybackState(ONE, "paused", anchor=Anchor(3, 235.0)))
    held = PlaybackState(TWO, "paused", anchor=Anchor(9, 0.5))
    assert handed(paused, TWO, 9, 0.5) == Outcome(
        State().put(held), effects=(ADOPTED,), result=NOW
    )
