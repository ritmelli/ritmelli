"""The link of this PC to the relay. A drop is an OSError, and the session may link
again. After Refused, or an `end` of the relay, it may not."""

import asyncio
import json
from collections.abc import AsyncIterator, Mapping
from contextlib import suppress
from typing import Any

import aiohttp

from ritmelli.kernel import Constant
from ritmelli.ports.session import from_server
from ritmelli.ports.session.from_server import CLOSED_AS, FromServer, Refused, Welcome

HEARTBEAT_S = Constant(10.0, "s", why="Only an unanswered ping shows a dead network.")
OPEN_S = Constant(10.0, "s", why="Past this, a new try does more than to wait.")
CLOSE_S = Constant(1.0, "s", why="The app waits only a moment for one it stops.")


class Link:
    def __init__(self, relay: str, app: str, session: aiohttp.ClientSession) -> None:
        self._url = f"{relay}/session/v1/link"
        self._app = app
        self._session = session
        self._socket: aiohttp.ClientWebSocketResponse | None = None
        self._ended = False

    async def open(self, *, invite: str | None, resume: str | None) -> Welcome:
        """Once. With a `resume`, the `invite` stays. What fails to open is closed."""
        hello = {"type": "hello", "protocol": 1, "app": self._app}
        hello |= {"invite": invite} if resume is None else {"resume": resume}
        size = int(from_server.SERVER_MESSAGE_BYTES) + 1
        try:
            async with asyncio.timeout(OPEN_S):
                self._socket = await self._session.ws_connect(
                    self._url, heartbeat=HEARTBEAT_S, compress=15, max_msg_size=size
                )
            if self._ended:
                raise ConnectionError
            async with asyncio.timeout(OPEN_S):
                with suppress(OSError):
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
        """Waits while the relay reads too slowly. Once the link is over, a caller gives
        it 0.1 s to fail, as asyncio logs a long one cancelled while it is packed, then
        cancels it: that ends the wait of all, which aiohttp keeps as one. A send that
        fails loses what the loop did not read, so it has two turns to read it first."""
        text = message if isinstance(message, str) else json.dumps(message)
        socket = await asyncio.sleep(0, await asyncio.sleep(0, self._up()))
        if self._ended:
            raise ConnectionError
        await socket.send_str(text)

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
        """Closes too, and is the last to say a thing. If it is down, nobody hears."""
        self._ended, text = True, json.dumps({"type": "end", "reason": reason})
        with suppress(OSError):
            async with asyncio.timeout(CLOSE_S):
                await self._up().send_str(text)
        await self.close(1000)

    async def close(self, code: int) -> None:
        """From any task: to who waits in `open` or `messages`, it is a drop."""
        self._ended = True
        with suppress(OSError):
            async with asyncio.timeout(CLOSE_S):
                await self._up().close(code=code)

    def _up(self) -> aiohttp.ClientWebSocketResponse:
        if self._socket is None:
            raise ConnectionError
        return self._socket

    async def _heard(self) -> Welcome | dict[str, Any]:
        """On a link that is down, the pong of aiohttp raises, with more still to read
        after the ping, and its answer to a close puts 1006 over the code it keeps."""
        socket = self._up()
        while True:
            with suppress(OSError):
                data: Any = (await socket.receive()).data
                break
        told = FromServer.read(data) if isinstance(data, str) else 4400
        if not isinstance(told, int):
            return told
        code = told if isinstance(data, str | bytes) else getattr(data, "code", data)
        if code in CLOSED_AS:
            await self.close(code)
            raise Refused(CLOSED_AS[code])
        raise ConnectionError
