import http.client
import ssl
import urllib.request
from urllib.error import HTTPError

import certifi

from ritmelli.kernel import Constant, Emit, runs
from ritmelli.ports.http.effects import Get, GetFailed, Got, Post, Posted, PostFailed

TIMEOUT = Constant(10.0, "s", why="A post that hangs holds the general rail.")
GET_TIMEOUT = Constant(
    3.0,
    "s",
    why="A get only asks whether its address answers: past this it counts as no"
    " answer, and the general rail it held is free again.",
)


def tls() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return context


@runs(Post, rail="general")
def post(effect: Post, emit: Emit, /) -> None:
    request = urllib.request.Request(effect.url, data=effect.body)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT, context=tls()) as reply:
            status: int = reply.status
    except (OSError, http.client.HTTPException) as error:
        emit(PostFailed(effect, str(error)))
    else:
        emit(Posted(effect, status))


@runs(Get, rail="general")
def get(effect: Get, emit: Emit, /) -> None:
    try:
        with urllib.request.urlopen(
            effect.url, timeout=GET_TIMEOUT, context=tls()
        ) as reply:
            status: int = reply.status
    except HTTPError as answer:
        emit(Got(effect, answer.code))
    except (OSError, http.client.HTTPException) as error:
        emit(GetFailed(effect, str(error)))
    else:
        emit(Got(effect, status))
