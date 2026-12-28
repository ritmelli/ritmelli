from dataclasses import replace

from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.as_stream import recording
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.ops.retire import Replay, retire
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, State, on
from ritmelli.sources.effects import Resolved


@on(Resolved)
def resolved(state: State, event: Resolved, /) -> Outcome[NowPlaying]:
    deck, held = state[PlaybackState], state[QueueState].waiting
    if isinstance(held, Replay):
        old = held.track
        if event.id and video_of(state, old.ref, old.video) != f"youtube:{event.id}":
            state, _ = retire(state)
        state = no_retries(state)
    if (track := deck.track) and track.ref.startswith("shelf:"):
        if (record := recording(state, track.ref, event)) is None:
            return play_failed(no_retries(state), "queue.audio_missing")
        stream = replace(track, ref=event.of.ref, video=event.id or record.youtube_id)
        state = state.put(replace(deck, track=stream))
    return play_stream(state, event)
