import http.client
import re
import ssl
import urllib.request
from collections.abc import Callable, Iterator
from email.message import Message
from typing import NamedTuple
from urllib.parse import urlsplit

from ritmelli.kernel import Constant
from ritmelli.ports.http.run import tls

TIMEOUT = Constant(
    10.0,
    "s",
    why="Reports leave one at a time: a server that stops answering holds the next.",
)


class Withdrawn(Exception): ...


class Answer(NamedTuple):
    status: int | None
    wait: float


def _opener_with_no_redirect(tls: ssl.SSLContext) -> urllib.request.OpenerDirector:
    opener = urllib.request.OpenerDirector()
    for each in (
        urllib.request.ProxyHandler(),
        urllib.request.HTTPHandler(),
        urllib.request.HTTPSHandler(context=tls),
    ):
        opener.add_handler(each)
    return opener


def _wait(headers: Message) -> float:
    limits = headers.get("X-Sentry-Rate-Limits", "").split(",")
    asked = [headers.get("Retry-After", ""), *limits]
    seconds = [re.match(r"\s*(\d+\.?\d*)", each) for each in asked]
    return max((float(each[1]) for each in seconds if each), default=0.0)


class Server:
    def __init__(self, dsn: str) -> None:
        self._tls = tls()
        to = urlsplit(dsn)
        key, host = to.netloc.split("@")
        self._address = f"{to.scheme}://{host}/api{to.path}/envelope/"
        self._headers = {
            "Content-Type": "application/x-sentry-envelope",
            "X-Sentry-Auth": f"Sentry sentry_version=7, sentry_key={key},"
            " sentry_client=ritmelli",
        }

    def post(self, envelope: bytes, may: Callable[[], bool] = lambda: True) -> Answer:
        """Asks may on the open connection, once the headers left and right before the
        envelope does. A no raises Withdrawn, and no byte of the envelope leaves."""

        def body() -> Iterator[bytes]:
            if not may():
                raise Withdrawn
            yield envelope

        headers = self._headers | {"Content-Length": str(len(envelope))}
        request = urllib.request.Request(self._address, body(), headers)
        try:
            opener = _opener_with_no_redirect(self._tls)
            with opener.open(request, timeout=TIMEOUT) as reply:
                return Answer(reply.status, _wait(reply.headers))
        except (OSError, ValueError, http.client.HTTPException):
            return Answer(None, 0.0)
