"""A page that connects as the app closes. Python 3.12 can accept it, and close the
server before it attaches the two. Then an assertion of asyncio fails, as in
https://github.com/python/cpython/issues/109564, and nothing of the app broke."""

import asyncio
from typing import Any, TypeGuard

from ritmelli import diagnostics

ATTACH = ("asyncio/base_events.py", "_attach")


def _late(error: object, /) -> TypeGuard[AssertionError]:
    if not isinstance(error, AssertionError):
        return False
    last = diagnostics.described(error, "asyncio")["fault"]["frames"][-1:]
    return [(each["file"], each["function"]) for each in last] == [ATTACH]


def heard(loop: asyncio.AbstractEventLoop, broke: dict[str, Any], /) -> None:
    """Takes what breaks in the loop while the server closes. The journal keeps the late
    page, with no report. Any other error goes where it went before."""
    error = broke.get("exception")
    if _late(error):
        diagnostics.fault(error, "asyncio", expected=True)
    else:
        loop.default_exception_handler(broke)
