from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.kernel import State


def same_refs(state: State, ref: str, /) -> set[str]:
    downloads = state[LibraryState].downloads
    fetched = {each.id for each in downloads if f"shelf:{each.record_id}" == ref}
    return {ref, video_of(state, ref), *fetched}
