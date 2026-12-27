"""Retry a drop (OSError). Close after Refused or the relay's end."""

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
        self._app, self._session, self._ended, self._ready = app, session, 0, False
        self._socket: aiohttp.ClientWebSocketResponse | None = None

    async def open(self, *, invite: str | None, resume: str | None) -> Welcome:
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
        """Give reads two turns before a failed send can lose the last frame. On stop,
        allow 0.1 s before cancelling all writes to avoid logs during compression."""
        text = message if isinstance(message, str) else json.dumps(message)
        socket = await asyncio.sleep(0, await asyncio.sleep(0, self._up()))
        if self._ended:
            raise ConnectionError
        await socket.send_str(text)
        self._ready = self._ready or json.loads(text).get("type") == "caps"

    async def messages(self) -> AsyncIterator[dict[str, object]]:
        """Raises Refused before a send fails for it. Stops after the relay's end."""
        while True:
            if not isinstance(told := await self._heard(), Welcome):
                yield told
                if told["type"] == "end":
                    return

    async def end(self, reason: str) -> None:
        """After caps, send end even if cancelled. Cancelling a read first can skip
        the wait for the relay's answer and lose the end."""
        self._ended = self._ended or 1000
        ends = asyncio.ensure_future(self._end(reason))
        try:
            await asyncio.shield(ends)
        finally:
            await asyncio.wait({ends})

    async def _end(self, reason: str) -> None:
        if self._ready:
            with suppress(OSError):
                async with asyncio.timeout(CLOSE_S):
                    await self._up().send_json({"type": "end", "reason": reason})
        await self.close(self._ended)

    async def close(self, code: int) -> None:
        self._ended = self._ended or code
        with suppress(OSError):
            await asyncio.wait_for(self._up().close(code=self._ended), CLOSE_S)

    def _up(self) -> aiohttp.ClientWebSocketResponse:
        if self._socket is None:
            raise ConnectionError
        return self._socket

    async def _heard(self) -> Welcome | dict[str, Any]:
        """Read past failed pongs. A failed close can mask the frame code with 1006."""
        socket = self._up()
        while True:
            with suppress(OSError):
                data: Any = (await socket.receive()).data
                break
        if self._ended:
            raise ConnectionError
        told = FromServer.read(data) if isinstance(data, str) else 4400
        if not isinstance(told, int):
            return told
        code = told if isinstance(data, str | bytes) else getattr(data, "code", data)
        if code in CLOSED_AS:
            self._ended = code
            raise Refused(CLOSED_AS[code])
        raise ConnectionError
