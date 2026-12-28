from collections.abc import Iterator

from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.kernel import State


def download_refs(state: State, ref: str, /) -> Iterator[str]:
    downloads = state[LibraryState].downloads
    return (each.id for each in downloads if f"shelf:{each.record_id}" == ref)


def track_video(state: State, ref: str, /) -> str | None:
    brought = download_refs(state, ref)
    found = (each.partition(":") for each in (next(brought, ref), video_of(state, ref)))
    return next((video for source, _, video in found if source == "youtube"), None)
