from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.origin_of import origin_of
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import State


def origin_fields(track: Track | None, /) -> dict[str, float]:
    origin = None if track is None else origin_of(track)
    return {"shelf": origin == "shelf", "youtube": origin == "youtube"}


def of_a_file(state: State, /) -> bool:
    """Whether the deck sounds from a file, so the internet is not to blame. A song
    saved as it plays is of the shelf at once, and may still sound from the stream. So
    each one saved since the app opened is taken for a stream until it opens again. One
    saved from a link is too while its record is on the shelf: the state does not tell
    its file from its link."""
    track, downloads = state[PlaybackState].track, state[LibraryState].downloads
    if track is None or track.ref in {f"shelf:{each.record_id}" for each in downloads}:
        return False
    record = played(state, track.ref)
    if record is not None and record.link is not None:
        return False
    return origin_of(track) == "shelf"
