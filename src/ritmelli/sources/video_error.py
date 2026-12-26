"""Whether the video itself does not play, for anybody, such as a private or a removed
one, and it is not YouTube that holds this PC back. A source tells only a text, so the
words decide."""

import re

VIDEO_FAULT = re.compile(
    r"video unavailable|this video is (?:not available|unavailable|private)"
    r"|private video|confirm your age|age[- ]restricted|has been removed|copyright",
    re.IGNORECASE,
)
RATE_LIMIT = re.compile(
    r"try again later|rate[- ]?limit|not a bot|too many requests|\b429\b",
    re.IGNORECASE,
)


def video_error(text: str) -> bool:
    return bool(VIDEO_FAULT.search(text)) and not RATE_LIMIT.search(text)
