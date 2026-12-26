"""What the app tells about a YouTube failure: its kind, the place that failed and the
yt-dlp version. The text of the failure picks the kind and goes no further."""

from json import JSONDecodeError
from typing import LiteralString

from yt_dlp.version import __version__

from ritmelli import diagnostics
from ritmelli.sources.child import MISREAD
from ritmelli.sources.youtube import errors

VERSION = int(__version__.replace(".", ""))


def kind(error: Exception, /) -> LiteralString:
    """An answer the code misread is always `other`: ytmusicapi puts the whole answer in
    the text of a missing key, and a title in it can read like a refusal. A page that
    refuses the PC is not JSON, so its words are only in the `doc` of the error."""
    if isinstance(error, MISREAD):
        return "other"
    text = str(error)
    if "not a bot" in text:
        return "bot"
    if errors.video_error(text):
        return "video"
    refused = isinstance(error, JSONDecodeError) and "automated queries" in error.doc
    return "limit" if refused or errors.RATE_LIMIT.search(text) else "other"


def unexplained(error: Exception, place: str, /) -> None:
    if kind(error) == "other":
        diagnostics.fault(error, place, expected=not isinstance(error, MISREAD))


def reason(error: Exception, place: LiteralString, /, **numbers: float) -> None:
    """Tells no fault: the child tells the one of an error that ends its request."""
    diagnostics.reason(f"youtube.{place}_{kind(error)}", yt_dlp=VERSION, **numbers)


def record(error: Exception, place: LiteralString, /, **numbers: float) -> None:
    reason(error, place, **numbers)
    unexplained(error, place)
