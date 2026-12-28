from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.kernel import State


def downloaded_id(state: State, ref: str | None, /) -> str | None:
    jobs = state[LibraryState].downloads
    return next((each.record_id for each in jobs if each.id == ref), None)


def played(state: State, ref: str | None, /) -> Record | None:
    shelf = state[LibraryState].shelf
    if (track := state[PlaybackState].track) and track.ref == ref:
        ref = ref_by_video(track.ref, track.video)
    if record := downloaded_id(state, ref):
        ref = f"shelf:{record}"
    return next(
        (
            each
            for each in shelf
            if ref in (f"shelf:{each.id}", f"youtube:{each.youtube_id}")
        ),
        None,
    )
