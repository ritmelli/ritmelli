from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.kernel import State


def track_video(state: State, ref: str, /) -> str | None:
    downloads = state[LibraryState].downloads
    brought = (each.id for each in downloads if f"shelf:{each.record_id}" == ref)
    found = (each.partition(":") for each in (next(brought, ref), video_of(state, ref)))
    return next((video for source, _, video in found if source == "youtube"), None)
