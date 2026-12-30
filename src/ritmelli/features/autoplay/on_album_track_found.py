from dataclasses import replace

from ritmelli.features.autoplay.ops.drop_same_song import drop_same_song
from ritmelli.features.autoplay.ops.look_again import look_again
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.ops.swap import swap
from ritmelli.features.autoplay.state import (
    AutoplayState,
    SimilarAsked,
    VideoAlbumTrack,
)
from ritmelli.features.library.ops.rows_to_keep import rows_to_keep
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.forget_swapped import forget_swapped
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import AlbumTrackFound
from ritmelli.storage.effects import SaveAlbumTracks


@on(AlbumTrackFound)
def swap_for_album_track(state: State, event: AlbumTrackFound, /) -> Outcome[Result]:
    autoplay, video = state[AutoplayState], event.of.hit.ref
    now = VideoAlbumTrack(video, event.track)
    rows = (*autoplay.looked_up, now)
    looking_up = tuple(each for each in autoplay.looking_up if each != video)
    kept = state.put(replace(autoplay, looked_up=rows, looking_up=looking_up))
    once = drop_same_song(swap(kept, video, event.track), event.track)
    ordered = order_by_tempo(once)
    looked_up = rows_to_keep(ordered.state, rows, now)
    trimmed = replace(ordered.state[AutoplayState], looked_up=looked_up)
    forgotten = forget_swapped(state, ordered.state.put(trimmed))
    after, head = forgotten.state, state[QueueState].items[:1]
    again = (NextChanged(),) if after[QueueState].items[:1] != head else ()
    saved = SaveAlbumTracks(looked_up)
    looked = look_again(after)
    effects = (*forgotten.effects, saved, *ordered.effects, *looked.effects)
    gone = len(once[QueueState].items) < len(state[QueueState].items)
    asked = (SimilarAsked(),) if gone else ()
    events = (*again, *looked.events, *asked)
    return Outcome(looked.state, effects=effects, events=events)
