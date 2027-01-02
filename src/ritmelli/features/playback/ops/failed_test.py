from dataclasses import replace

from ritmelli.features.playback.ops.failed import failed
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.kernel import Message, State
from ritmelli.sources.effects import Resolve


def test_failed_takes_the_track_off_the_deck_and_keeps_the_error() -> None:
    refused = Message("queue.play_failed", {"title": "One"}, "Could not play One.")
    one = Track("mock:one", "One")
    deck = PlaybackState(
        one, "loading", anchor=Anchor(0, 200.0), starting=True, load_sent=True
    )
    loading = State().put(replace(deck, backup=(Resolve(one.ref),)))
    assert failed(loading, refused)[PlaybackState] == PlaybackState(error=refused)
