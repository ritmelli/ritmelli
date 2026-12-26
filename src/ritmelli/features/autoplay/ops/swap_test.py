from ritmelli.features.autoplay.ops.swap import swap
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack

CLIP = "youtube:clip0000001"
RECORD = Record("clip0000001", "Clip", 200.0, "clip0000001", None, None, "2026-01-01")
HEAD = Entry("q1", "shelf:clip0000001", "Clip", 200.0, similar=True, kind="video")
QUEUED = State().put(QueueState(items=(HEAD,)))
SAVED = QUEUED.put(LibraryState(shelf=(RECORD,)))


def test_its_album_track_takes_the_place_of_a_saved_clip_and_of_its_video() -> None:
    back = Entry("q1", HEAD.ref, "Clip", similar=True, video="clip0000001")
    state = SAVED.put(QueueState(items=(back,)))
    album = AlbumTrack("youtube:album000001", "Album", "Artist", None, 238.0)
    swapped = Entry(
        "q1", album.ref, "Album", 238.0, "Artist", similar=True, kind="song"
    )
    assert swap(state, CLIP, album)[QueueState].items == (swapped,)
