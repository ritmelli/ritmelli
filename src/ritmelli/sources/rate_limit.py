"""The words of a YouTube that holds this PC back, whatever song it was asked for."""

import re

RATE_LIMIT = re.compile(
    r"try again later|rate[- ]?limit|not a bot|too many requests|\b429\b",
    re.IGNORECASE,
)
