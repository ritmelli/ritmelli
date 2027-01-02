from ritmelli.features.autoplay.ops.songs import by_artist, held_video
from ritmelli.features.autoplay.ops.with_album_tracks import lookups, matches
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.without import without
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack


def keep_one_copy(state: State, track: AlbumTrack | None, /) -> State:
    if track is None:
        return state
    known, names = lookups(state), by_artist((track,))

    def same(item: Entry | Track, /) -> bool:
        rows = matches(known, video := held_video(state, item))
        heard = by_artist(rows.values(), item)
        return track.ref in {video, *rows} or not names.isdisjoint(heard)

    deck = state[PlaybackState].track
    copies = [each for each in state[QueueState].items if same(each)]
    loose = [each for each in copies if each.similar and not each.pinned]
    here = (deck and same(deck)) or any(not each.similar for each in copies)
    first = min(loose, key=lambda each: each.ref != track.ref, default=None)
    return without(state, {e.qid for e in loose if here or e is not first})
