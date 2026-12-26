from ritmelli.audio.effects import AdoptDeck, LoudnessMeasured
from ritmelli.features.library.on_loudness_measured import loudness_measured
from ritmelli.features.library.state import LibraryState, VideoLoudness
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import SaveLoudness

DECK = PlaybackState(Track("youtube:aaaaaaaaaaa", "Deck"), "playing")


def test_the_oldest_loudness_past_500_leaves_the_state_and_the_disk() -> None:
    old = tuple(VideoLoudness(f"youtube:{n:011d}", -20.0) for n in range(500))
    start = State().put(LibraryState(loudness=old)).put(DECK)
    loudness = (*old[1:], VideoLoudness("youtube:aaaaaaaaaaa", -14.3))
    assert loudness_measured(start, LoudnessMeasured(AdoptDeck(), -14.26)) == Outcome(
        start.put(LibraryState(loudness=loudness)), effects=(SaveLoudness(loudness),)
    )
