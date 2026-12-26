from ritmelli.features.library.state import LibraryState, Record
from ritmelli.kernel import State


def video_title(state: State, record: Record, /) -> str:
    downloads = state[LibraryState].downloads
    labels = (each.label for each in downloads if each.record_id == record.id)
    return next(labels, record.title)
