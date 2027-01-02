from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.keep_trying import LOOKUP, look_for_file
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
def audio_missing(state: State, event: AudioMissing, /) -> Outcome[Result]:
    if event.of.lane == LOOKUP:
        return Outcome(state, look_for_file(state, f"shelf:{event.of.record}"))
    deck, retrying = state[PlaybackState], state[QueueState].retrying
    if deck.track and (link := link_of(state, deck.track.ref)):
        return Outcome(state, reply_on=Resolve(link, lane="deck.load"))
    left = no_retries(state)
    went = went_on(left) if retrying and deck.status == "loading" else None
    return stream_instead(state) or went or play_failed(left, "queue.audio_missing")
