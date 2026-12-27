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


class FromServer:
    @staticmethod
    def read(text: str) -> Welcome | dict[str, Any] | int:
        """A number is the code to close with. An error of json can keep the text,
        secret and all, so none comes from here, nor its RecursionError: each Python has
        its own limit of open brackets. int refuses NaN and Infinity: JSON has none."""
        if len(text.encode()) > SERVER_MESSAGE_BYTES:
            return 1009
        message: Any = None
        with suppress(ValueError, RecursionError):
            message = json.loads(text, parse_constant=int)
        match message:
            case {
                "type": "welcome",
                "session": str(session),
                "place": str(place),
                "resume": str(resume),
            }:
                fits = len(resume) <= SECRET_CHARS
                return Welcome(session, place, resume) if fits else 4400
            case {"type": "mic", "on": bool()}:
                return message
            case {"type": "end", "reason": str(reason)}:
                reason = reason if reason in ENDS.split() else "failed"
                return message | {"reason": reason}
            case {"type": str(later)} if later not in ("welcome", "mic", "end"):
                return message
            case _:
                return 4400
