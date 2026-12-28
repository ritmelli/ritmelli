from dataclasses import replace

from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.video_id import VIDEO
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.kernel import Outcome, State, on
from ritmelli.sources.effects import Resolved


@on(Resolved)
def resolved(state: State, event: Resolved, /) -> Outcome[NowPlaying]:
    deck = state[PlaybackState]
    if (track := deck.track) and VIDEO.fullmatch(event.id or ""):
        before = ref_by_video(track.ref, track.video)
        if before != track.ref and track.video != event.id:
            state, _ = retire(state)
            fresh = Track(track.ref, track.ref.removeprefix("youtube:"))
            state = state.put(replace(deck, track=fresh))
    return play_stream(state, event)
