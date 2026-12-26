"""The link of this PC to the relay. A drop is an OSError, and the session may link
again. After Refused, or an `end` of the relay, it may not."""

import asyncio
import json
from collections.abc import AsyncIterator, Mapping
from contextlib import suppress
from typing import Any, NamedTuple
from weakref import WeakSet

import aiohttp

from ritmelli.kernel import Constant
from ritmelli.ports.session.effects import EndReason

SERVER_MESSAGE_BYTES = Constant(8192, "bytes", why="A long spoken request fits in it.")
SECRET_CHARS = Constant(64, "letters", why="The relay gives 43, with room to grow.")
HEARTBEAT_S = Constant(10.0, "s", why="Only an unanswered ping shows a dead network.")
OPEN_S = Constant(10.0, "s", why="Past this, a new try does more than to wait.")
CLOSE_S = Constant(1.0, "s", why="A session has 2 s to leave when the app stops it.")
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


class Link:
    def __init__(self, relay: str, app: str, session: aiohttp.ClientSession) -> None:
        self._url = f"{relay}/session/v1/link"
        self._app = app
        self._session = session
        self._socket: aiohttp.ClientWebSocketResponse | None = None
        self._sending: WeakSet[asyncio.Task[None]] = WeakSet()

    async def open(self, *, invite: str | None, resume: str | None) -> Welcome:
        """Once. With a `resume`, the `invite` stays. What fails to open is closed."""
        hello = {"type": "hello", "protocol": 1, "app": self._app}
        hello |= {"invite": invite} if resume is None else {"resume": resume}
        size = int(SERVER_MESSAGE_BYTES) + 1
        try:
            async with asyncio.timeout(OPEN_S):
                self._socket = await self._session.ws_connect(
                    self._url, heartbeat=HEARTBEAT_S, compress=15, max_msg_size=size
                )
            async with asyncio.timeout(OPEN_S):
                await self.say(hello)
                while not isinstance(told := await self._heard(), Welcome):
                    if told["type"] == "end":
                        raise Refused(told["reason"])
                return told
        except BaseException as error:
            await self.close(1000)
            if isinstance(error, aiohttp.ClientError):
                raise ConnectionError from error
            raise

    async def say(self, message: Mapping[str, object] | str) -> None:
        """Waits while the relay reads too slowly, until the link closes. All sends wait
        in aiohttp for one future: in a task each, a cancel stops only its own."""
        text = message if isinstance(message, str) else json.dumps(message)
        sending = asyncio.ensure_future(self._up().send_str(text))
        self._sending.add(sending)
        await asyncio.wait({sending})
        if sending.cancelled():
            raise ConnectionError
        sending.result()

    async def messages(self) -> AsyncIterator[dict[str, object]]:
        """Stops only after an `end`. A later type and a crooked command come as they
        are: who reads them ignores the first and refuses the second."""
        while True:
            told = await self._heard()
            if not isinstance(told, Welcome):
                yield told
                if told["type"] == "end":
                    return

    async def end(self, reason: str) -> None:
        """Closes too. On a link that is down, there is nobody to tell."""
        with suppress(OSError):
            async with asyncio.timeout(CLOSE_S):
                await self.say({"type": "end", "reason": reason})
        await self.close(1000)

    async def close(self, code: int) -> None:
        """From any task: to who waits in `messages`, it is a drop."""
        with suppress(OSError):
            async with asyncio.timeout(CLOSE_S):
                await self._up().close(code=code)
        self._let_go()

    def _up(self) -> aiohttp.ClientWebSocketResponse:
        if self._socket is None:
            raise ConnectionError
        return self._socket

    def _let_go(self) -> None:
        for sending in self._sending:
            sending.cancel()

    async def _heard(self) -> Welcome | dict[str, Any]:
        frame = await (socket := self._up()).receive()
        code = 4400 if frame.type is aiohttp.WSMsgType.BINARY else socket.close_code
        told = read(frame.data) if frame.type is aiohttp.WSMsgType.TEXT else code
        if isinstance(told, Welcome | dict):
            return told
        if told in CLOSED_AS:
            await self.close(told)
            raise Refused(CLOSED_AS[told])
        self._let_go()
        raise ConnectionError
