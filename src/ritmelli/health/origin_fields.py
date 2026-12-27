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
    each one saved since the app opened is taken for a stream until it opens again."""
    track, downloads = state[PlaybackState].track, state[LibraryState].downloads
    if track is None or track.ref in {f"shelf:{each.record_id}" for each in downloads}:
        return False
    return origin_of(track) == "shelf"
