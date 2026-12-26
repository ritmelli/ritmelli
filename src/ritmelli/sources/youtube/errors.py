import re

from ritmelli.kernel import Constant
from ritmelli.sources.video_error import RATE_LIMIT as RATE_LIMIT
from ritmelli.sources.video_error import video_error as video_error

TAGS = re.compile(r"^(ERROR:\s*)?(\[[^\]]+\]\s*)*")
LONGEST = Constant(160, "characters", why="As long a reason as v0.7.0 showed.")


def message(error: BaseException) -> str:
    text = TAGS.sub("", str(error)).strip()
    return text[: int(LONGEST)] or type(error).__name__
