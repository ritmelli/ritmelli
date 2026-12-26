"""What the relay says, one text at a time, and what a close of the link means."""

import json
from contextlib import suppress
from typing import Any, NamedTuple

from ritmelli.kernel import Constant
from ritmelli.ports.session.effects import EndReason

SERVER_MESSAGE_BYTES = Constant(8192, "bytes", why="A long spoken request fits in it.")
SECRET_CHARS = Constant(64, "letters", why="The relay gives 43, with room to grow.")
CLOSED_AS: dict[int, EndReason] = {
    **dict.fromkeys((1002, 1007, 1009, 4400), "refused"),
    4401: "expired",
    4426: "outdated",
}
ENDS = "host_left call_ended replaced expired refused stopped limit idle restart"


class Refused(Exception):
    def __init__(self, reason: EndReason) -> None:
        self.reason: EndReason = reason


class Welcome(NamedTuple):
    session: str
    place: str
    resume: str


def read(text: str) -> Welcome | dict[str, Any] | int:
    """A number is the code to close with. The error of json keeps the text, secret and
    all, so none comes from here. int refuses NaN and Infinity, which are not JSON."""
    if len(text.encode()) > SERVER_MESSAGE_BYTES:
        return 1009
    message: Any = None
    with suppress(ValueError, RecursionError):
        message = json.loads(text, parse_constant=int)
    match message:
        case {"type": "welcome", "session": str(s), "place": str(p), "resume": str(r)}:
            return Welcome(s, p, r) if len(r) <= SECRET_CHARS else 4400
        case {"type": "mic", "on": bool()}:
            return message
        case {"type": "end", "reason": str(reason)}:
            return message | {"reason": reason if reason in ENDS.split() else "failed"}
        case {"type": str(later)} if later not in ("welcome", "mic", "end"):
            return message
        case _:
            return 4400
