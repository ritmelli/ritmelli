import http.client
import io
import json
import threading
import urllib.request as web
from typing import Any
from unicodedata import category

from ritmelli.kernel import Constant, Emit, Event, runs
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
MOST_INTERIM = 10
TIMEOUT = Constant(
    10.0, "s", why="Past this the person is better told that the relay did not answer."
)


class Lines(io.BufferedReader):
    """Keeps the last line read, an empty one at the end of a head and of the chunks. A
    buffer over 1 would wait for bytes past the reply, on a connection left open."""

    last = b"\r\n"

    def read(self, size: int, /) -> bytes:
        """A chunk can give a negative size. A read of -1 ends with the connection."""
        if size != abs(size):
            raise ValueError
        return super().read(size)

    def readline(self, size: int, /) -> bytes:
        self.last = super().readline(size)
        return self.last


def _line(text: str, /) -> str:
    """The text with no control character and no line or paragraph separator."""
    shown = "".join(each for each in text if category(each) not in ("Cc", "Zl", "Zp"))
    return shown.strip()[:MOST_LETTERS].rstrip()


def _to_final(reply: Any, /) -> None:
    """http.client stops at an interim reply that is no 100, and sees no chunks when a
    space follows the word that announces them. A 101 is no interim reply."""
    for _ in range(MOST_INTERIM):
        if 101 < reply.status < 200:
            reply.headers = None
            reply.begin()
    if reply.getheader("Transfer-Encoding", "").strip(" \t").lower() == "chunked":
        reply.chunked, reply.chunk_left, reply.length = True, None, None


def _asked(effect: FindInvite, /) -> Event:
    """No handler follows a redirect: a place never comes from another address."""
    data, form = {"invite": effect.invite}, {"Content-Type": "application/json"}
    address, sent = f"{RELAY}/session/v1/invite", json.dumps(data).encode()
    request = web.Request(address, sent, form)
    opener = web.OpenerDirector()
    try:
        for each in (web.ProxyHandler(), web.UnknownHandler(), web.HTTPHandler()):
            opener.add_handler(each)
        opener.add_handler(web.HTTPSHandler(context=tls()))
        with opener.open(request, timeout=TIMEOUT) as reply:
            _to_final(reply)
            if reply.status != 200:
                gone = reply.status == 404
                return InviteRefused(effect) if gone else InviteUnreached(effect)
            reply.fp = lines = Lines(reply.fp, 1)
            body, head = reply.read(MOST_BYTES + 1), reply.headers
            sizes = {len(body), *map(int, head.get_all("Content-Length", []))}
            whole = len(sizes) == 1 and lines.last == b"\r\n" and not head.defects
            match whole and len(body) <= MOST_BYTES and json.loads(body):
                case {"place": str(place), "by": str(by)} if _line(place) and _line(by):
                    return InviteFound(effect, _line(place), _line(by))
                case _:
                    return InviteUnreached(effect)
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        return InviteUnreached(effect)


def _tell(effect: FindInvite, emit: Emit, /) -> None:
    """The timeout of a request holds for each step of its socket, so a relay that sends
    a letter at a time outlasts it. This one holds for the whole answer."""
    said: list[Event] = []
    asker = threading.Thread(target=lambda: said.append(_asked(effect)))
    asker.start()
    asker.join(TIMEOUT)
    emit(said[0] if said else InviteUnreached(effect))


@runs(FindInvite, rail="general")
def find_invite(effect: FindInvite, emit: Emit, /) -> None:
    threading.Thread(target=_tell, args=(effect, emit), daemon=True).start()
