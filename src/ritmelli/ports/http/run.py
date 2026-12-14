import http.client
import ssl
import threading
import urllib.request
from urllib.error import HTTPError

import certifi

from ritmelli.kernel import Constant, Emit, runs
from ritmelli.ports.http.effects import Get, GetFailed, Got, Post, Posted, PostFailed

TIMEOUT = Constant(10.0, "s", why="A post that hangs holds the general rail.")
GET_TIMEOUT = Constant(
    3.0,
    "s",
    why="A get only asks whether its address answers: past this it counts"
    " as no answer.",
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


def _ask(effect: Get, /) -> Got | GetFailed:
    try:
        with urllib.request.urlopen(
            effect.url, timeout=GET_TIMEOUT, context=tls()
        ) as reply:
            status: int = reply.status
    except HTTPError as answer:
        return Got(effect, answer.code)
    except (OSError, http.client.HTTPException) as error:
        return GetFailed(effect, str(error))
    return Got(effect, status)


def _tell(effect: Get, emit: Emit, /) -> None:
    told: list[Got | GetFailed] = []
    asking = threading.Thread(target=lambda: told.append(_ask(effect)), daemon=True)
    asking.start()
    asking.join(GET_TIMEOUT)
    emit(told[0] if told else GetFailed(effect, f"no answer in {GET_TIMEOUT:g} s"))


@runs(Get, rail="general")
def get(effect: Get, emit: Emit, /) -> None:
    threading.Thread(target=_tell, args=(effect, emit), daemon=True).start()
