from collections.abc import Iterator

from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.kernel import State


def download_refs(state: State, ref: str, /) -> Iterator[str]:
    downloads = state[LibraryState].downloads
    return (each.id for each in downloads if f"shelf:{each.record_id}" == ref)


def record_refs(state: State, ref: str, /) -> set[str]:
    return {ref, video_of(state, ref), *download_refs(state, ref)}


def track_video(state: State, ref: str, /) -> str | None:
    brought = next(download_refs(state, ref), ref)
    target = brought if brought.startswith("youtube:") else video_of(state, ref)
    source, _, video = target.partition(":")
    return video if source == "youtube" else None
