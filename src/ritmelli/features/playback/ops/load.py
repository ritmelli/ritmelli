from dataclasses import replace

from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.clamped import clamped
from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.video_id import same_video
from ritmelli.features.queue.ops.waits_for_similar import ends_wait
from ritmelli.kernel import State
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import FindAudio


def using_save(state: State, track: Track, play: bool, /) -> State:
    jobs = state[LibraryState].downloads
    if not jobs:
        return state
    marked = tuple(
        replace(j, play=play) if same_video(j.id, track.ref) else j for j in jobs
    )
    return state.put(replace(state[LibraryState], downloads=marked))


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
    found = find_stream(track.ref, "deck.load", track.similar)
    loading = no_retries(ends_wait(state.put(deck)))
    return using_save(loading, track, False), found
