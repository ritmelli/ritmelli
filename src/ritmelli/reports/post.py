import http.client
import re
import urllib.request
from email.message import Message
from typing import NamedTuple
from urllib.parse import urlsplit

from ritmelli.ports.http.run import TIMEOUT, tls


class Answer(NamedTuple):
    status: int | None
    wait: float


def _opener_with_no_redirect() -> urllib.request.OpenerDirector:
    opener = urllib.request.OpenerDirector()
    for each in (
        urllib.request.ProxyHandler(),
        urllib.request.HTTPHandler(),
        urllib.request.HTTPSHandler(context=tls()),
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
        to = urlsplit(dsn)
        key, host = to.netloc.split("@")
        self._address = f"{to.scheme}://{host}/api{to.path}/envelope/"
        self._headers = {
            "Content-Type": "application/x-sentry-envelope",
            "X-Sentry-Auth": f"Sentry sentry_version=7, sentry_key={key},"
            " sentry_client=ritmelli",
        }

    def post(self, envelope: bytes) -> Answer:
        request = urllib.request.Request(self._address, envelope, self._headers)
        try:
            with _opener_with_no_redirect().open(request, timeout=TIMEOUT) as reply:
                return Answer(reply.status, _wait(reply.headers))
        except (OSError, ValueError, http.client.HTTPException):
            return Answer(None, 0.0)
