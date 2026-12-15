from dataclasses import replace

from ritmelli.features.playback.ops.clamped import clamped
from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.kernel import State
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import FindAudio


def load(
    state: State, track: Track, start: float, repeat: bool, /
) -> tuple[State, Resolve | FindAudio]:
    deck = replace(
        state[PlaybackState],
        track=track,
        status="loading",
        error=None,
        repeat=repeat,
        anchor=Anchor(0, clamped(start, track.duration)),
        gain_db=None,
        starting=True,
        load_sent=False,
    )
    found = find_stream(track.ref, "deck.load", similar=track.similar)
    return no_retries(state.put(deck)), found
