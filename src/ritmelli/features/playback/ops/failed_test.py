from ritmelli.features.playback.ops.failed import failed
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.kernel import Message, State
from ritmelli.sources.effects import Resolve


def test_failed_takes_the_track_off_the_deck_and_keeps_the_error() -> None:
    refused = Message("queue.play_failed", {"title": "One"}, "Could not play One.")
    one = Track("mock:one", "One")
    asked, at = (Resolve(one.ref),), Anchor(0, 200.0)
    deck = PlaybackState(
        one, "loading", anchor=at, starting=True, load_sent=True, backup=asked
    )
    loading = State().put(deck)
    assert failed(loading, refused)[PlaybackState] == PlaybackState(error=refused)
