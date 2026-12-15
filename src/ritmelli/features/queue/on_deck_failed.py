from ritmelli.audio.effects import DeckFailed
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve


@on(DeckFailed)
def deck_failed(state: State, event: DeckFailed, /) -> Outcome[Result]:
    track = state[PlaybackState].track
    if (
        track is not None
        and track.similar
        and track.ref.startswith("youtube:")
        and event.of.stream.startswith(("https://", "http://"))
    ):
        backup = Resolve(track.ref, attempt=2, similar=True, lane="deck.load")
        return Outcome(state, reply_on=backup)
    return stream_failed(state, event.reason, None)
