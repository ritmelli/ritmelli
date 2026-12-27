from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.video_id import video_id


def from_youtube(asked: str, /) -> bool:
    return VIDEO_KEY.fullmatch(asked) is not None


def pasted_from_youtube(given: str, /) -> bool:
    return video_id(given) not in (None, given)


def other_video(ref: str, video: str | None, /) -> str | None:
    return None if ref == f"youtube:{video}" else video
