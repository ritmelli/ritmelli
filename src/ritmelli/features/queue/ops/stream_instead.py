from dataclasses import replace

from ritmelli.features.library.ops.heard_as import heard_as
from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.as_stream import as_stream
from ritmelli.kernel import Outcome, State


def stream_instead(state: State, /) -> Outcome[NowPlaying] | None:
    deck = state[PlaybackState]
    track = deck.track
    if track is None or not track.ref.startswith("shelf:"):
        return None
    streamed = as_stream(state, track)
    if streamed is None:
        return None
    state = heard_as(state, track.ref, streamed.ref)
    found = find_stream(streamed.ref, "deck.load", streamed.similar)
    loading = replace(deck, track=streamed, load_sent=False)
    return Outcome(state.put(loading), reply_on=found)
