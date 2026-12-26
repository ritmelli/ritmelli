from dataclasses import replace

from ritmelli.audio.effects import LoudnessMeasured
from ritmelli.features.library.ops.loudness_for import loudness_for
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.ops.video_left import video_left
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.storage.effects import SaveLoudness, SaveShelf


@on(LoudnessMeasured)
def loudness_measured(state: State, event: LoudnessMeasured, /) -> Outcome[Result]:
    track, library = state[PlaybackState].track, state[LibraryState]
    if track is None:
        return Outcome(state)
    ref = event.of.tag or track.ref
    record = played(state, ref)
    if record is None:
        video = video_left(state, ref)
        loudness = loudness_for(state, video, event.lufs)
        kept = state.put(replace(library, loudness=loudness))
        return Outcome(kept, effects=(SaveLoudness(loudness),))
    shelf = tuple(
        replace(each, lufs=event.lufs) if each is record else each
        for each in library.shelf
    )
    kept = state.put(replace(library, shelf=shelf))
    return Outcome(kept, effects=(SaveShelf(shelf),))
