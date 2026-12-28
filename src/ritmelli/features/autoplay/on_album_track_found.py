from dataclasses import replace

from ritmelli.features.autoplay.ops.look_again import look_again
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.ops.songs import drop_same_song
from ritmelli.features.autoplay.ops.swap import swap
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.library.ops.rows_to_keep import rows_to_keep
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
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
    swapped = swap(kept, video, event.track)
    ordered = order_by_tempo(drop_same_song(swapped, state[PlaybackState].track))
    looked_up = rows_to_keep(ordered.state, rows, now)
    trimmed = replace(ordered.state[AutoplayState], looked_up=looked_up)
    after = ordered.state.put(trimmed)
    head = state[QueueState].items[:1]
    again = (NextChanged(swapped=True),) if after[QueueState].items[:1] != head else ()
    saved = SaveAlbumTracks(looked_up)
    looked = look_again(after)
    effects = (saved, *ordered.effects, *looked.effects)
    events = (*again, *looked.events)
    return Outcome(looked.state, effects=effects, events=events)
