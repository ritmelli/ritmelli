import http.client
import io
import json
import threading
import urllib.request
from unicodedata import category
from urllib.error import HTTPError

from ritmelli.kernel import Constant, Emit, runs
from ritmelli.ports.http.run import tls
from ritmelli.ports.invite.effects import (
    FindInvite,
    InviteFound,
    InviteRefused,
    InviteUnreached,
)

RELAY = "https://session.ritmelli.com"
MOST_BYTES = 4096
MOST_LETTERS = 100
TIMEOUT = Constant(
    10.0, "s", why="Past this the person is better told that the relay did not answer."
)

type Answer = InviteFound | InviteRefused | InviteUnreached


class Unmoved(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_moved: object, **_named: object) -> None:
        """No request follows a redirect, which stays the error status it is: the place
        of an invite never comes from another address."""


class Lines(io.BufferedReader):
    """Keeps the last line read, which is empty at the end of the head of a reply and at
    the end of its chunks. It takes a buffer of 1: a longer one waits for bytes past the
    reply, for as long as the relay keeps the connection open."""

    last = b"\r\n"

    def read(self, size: int, /) -> bytes:
        """A chunk can give a negative size, and a read of -1 goes on until the relay
        hangs up."""
        if size < 0:
            raise ValueError
        return super().read(size)

    def readline(self, size: int, /) -> bytes:
        self.last = super().readline(size)
        return self.last


def _line(text: str, /) -> str:
    """The text with no control character and no line or paragraph separator."""
    shown = "".join(each for each in text if category(each) not in ("Cc", "Zl", "Zp"))
    return shown.strip()[:MOST_LETTERS].rstrip()


def _asked(effect: FindInvite, /) -> Answer:
    request = urllib.request.Request(
        f"{RELAY}/session/v1/invite",
        data=json.dumps({"invite": effect.invite}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        https = urllib.request.HTTPSHandler(context=tls())
        opener = urllib.request.build_opener(Unmoved, https)
        with opener.open(request, timeout=TIMEOUT) as reply:
            reply.fp = lines = Lines(reply.fp, 1)
            body, head = reply.read(MOST_BYTES + 1), reply.headers
            sizes = head.get_all("Content-Length", [])
            ended = lines.last == b"\r\n" and not head.defects
            whole = ended and all(int(size) == len(body) for size in sizes)
            if len(body) > MOST_BYTES or not whole:
                return InviteUnreached(effect)
            status, said = reply.status, json.loads(body)
    except HTTPError as answer:
        gone = answer.code == 404
        return InviteRefused(effect) if gone else InviteUnreached(effect)
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        return InviteUnreached(effect)
    match status, said:
        case 200, {"place": str(place), "by": str(by)} if _line(place) and _line(by):
            return InviteFound(effect, _line(place), _line(by))
        case _:
            return InviteUnreached(effect)


def _tell(effect: FindInvite, emit: Emit, /) -> None:
    """The timeout of a request holds for each step of its socket, so a relay that sends
    a letter at a time outlasts it. This one holds for the whole answer."""
    said: list[Answer] = []
    asker = threading.Thread(target=lambda: said.append(_asked(effect)))
    asker.start()
    asker.join(TIMEOUT)
    emit(said[0] if said else InviteUnreached(effect))


@runs(FindInvite, rail="general")
def find_invite(effect: FindInvite, emit: Emit, /) -> None:
    threading.Thread(target=_tell, args=(effect, emit), daemon=True).start()
