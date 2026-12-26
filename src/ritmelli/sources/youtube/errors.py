import re

from ritmelli.kernel import Constant
from ritmelli.sources.rate_limit import RATE_LIMIT

VIDEO_FAULT = re.compile(
    r"video unavailable|this video is (?:not available|unavailable|private)"
    r"|private video|confirm your age|age[- ]restricted|has been removed|copyright",
    re.IGNORECASE,
)
TAGS = re.compile(r"^(ERROR:\s*)?(\[[^\]]+\]\s*)*")
LONGEST = Constant(160, "characters", why="As long a reason as v0.7.0 showed.")


def video_error(text: str) -> bool:
    return bool(VIDEO_FAULT.search(text)) and not RATE_LIMIT.search(text)


def message(error: BaseException) -> str:
    text = TAGS.sub("", str(error)).strip()
    return text[: int(LONGEST)] or type(error).__name__
