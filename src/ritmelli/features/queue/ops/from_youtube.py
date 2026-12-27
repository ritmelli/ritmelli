from ritmelli.features.library.ops.read_only import read_only
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.video_id import video_id
from ritmelli.kernel import State


def from_youtube(asked: str, /) -> bool:
    return VIDEO_KEY.fullmatch(asked) is not None


def pasted_from_youtube(given: str, /) -> bool:
    return video_id(given) not in (None, given)


def youtube_answered(state: State, ref: str, video: str | None, /) -> bool:
    library = state[LibraryState]
    unsure = [each.youtube_id for each in library.shelf if not each.from_youtube]
    asked = read_only(state) or ref in [each.id for each in library.downloads]
    return ref == f"youtube:{video}" and asked and video not in unsure
