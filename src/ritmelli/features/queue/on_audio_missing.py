from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.link_of import link_of
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.ops.stream_instead import stream_instead
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import AudioMissing


@on(AudioMissing)
def audio_missing(state: State, _event: AudioMissing, /) -> Outcome[Result]:
    track = state[PlaybackState].track
    if track and (link := link_of(state, track.ref)):
        return Outcome(state, reply_on=Resolve(link, lane="deck.load"))
    if streamed := stream_instead(state):
        return streamed
    left = no_retries(state)
    waits = state[QueueState].retrying and state[PlaybackState].status == "loading"
    went = went_on(left) if waits else None
    return went or play_failed(left, "queue.audio_missing")
