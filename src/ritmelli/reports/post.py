import http.client
import re
import urllib.request
from email.message import Message
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import urlsplit

from ritmelli.ports.http.run import TIMEOUT, tls


class Answer(NamedTuple):
    status: int | None
    wait: float


def _wait(headers: Message) -> float:
    limits = headers.get("X-Sentry-Rate-Limits", "").split(",")
    asked = [headers.get("Retry-After", ""), *limits]
    seconds = [re.match(r"\s*(\d+)", each) for each in asked]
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
            with urllib.request.urlopen(
                request, timeout=TIMEOUT, context=tls()
            ) as reply:
                return Answer(reply.status, _wait(reply.headers))
        except HTTPError as refusal:
            return Answer(refusal.code, _wait(refusal.headers))
        except (OSError, http.client.HTTPException):
            return Answer(None, 0.0)
