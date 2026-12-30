from dataclasses import replace

from ritmelli.features.library.ops.heard_as import heard_as
from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.as_stream import as_stream
from ritmelli.features.queue.ops.keep_trying import LOOKUP, look_for_file
from ritmelli.features.queue.ops.link_of import link_of
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import AudioMissing


@on(AudioMissing)
def audio_missing(state: State, event: AudioMissing, /) -> Outcome[Result]:
    if event.of.lane == LOOKUP:
        return Outcome(state, look_for_file(state, f"shelf:{event.of.record}"))
    match state[PlaybackState]:
        case PlaybackState(track=Track() as track) as deck if streamed := as_stream(
            state, track
        ):
            state = heard_as(state, track.ref, streamed.ref)
            found = find_stream(streamed.ref, "deck.load", streamed.similar)
            return Outcome(state.put(replace(deck, track=streamed)), reply_on=found)
        case PlaybackState(track=Track(ref)) if link := link_of(state, ref):
            return Outcome(state, reply_on=Resolve(link, lane="deck.load"))
        case deck:
            retrying = state[QueueState].retrying and deck.status == "loading"
            left = no_retries(state)
            went = went_on(left) if retrying else None
            return went or play_failed(left, "queue.audio_missing")
