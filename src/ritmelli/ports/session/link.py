"""One link of a session to the relay. `Refused` says that the session is over, and an
OSError that only this link is: a new one can take its place."""

import asyncio
import json
from collections.abc import AsyncGenerator, Mapping
from contextlib import suppress
from typing import Any

import aiohttp
from aiohttp import ClientWebSocketResponse as Dialed

from ritmelli.kernel import Constant
from ritmelli.ports.session import from_server
from ritmelli.ports.session.from_server import CLOSED_AS, FromServer, Refused, Welcome

OPEN_S = Constant(10.0, "s", why="The relay has this to answer, and again to welcome.")
HEARTBEAT_S = Constant(10.0, "s", why="No answer to a ping in half of this is a drop.")
END_S = Constant(0.5, "s", why="A long message may still be on its way out.")
CLOSE_S = Constant(1.0, "s", why="The app waits little for the session child to leave.")


class Link:
    """Whoever calls `open` also calls `end` or `close`, whatever was raised."""

    def __init__(self, relay: str, app: str, session: aiohttp.ClientSession) -> None:
        self._address, self._app = f"{relay}/session/v1/link", app
        self._session = session
        self._socket: Dialed | None = None
        self._leaving: asyncio.Task[None] | None = None
        self._code, self._spoke = 0, False

    async def open(self, *, invite: str | None, resume: str | None) -> Welcome:
        """After it, say the caps first: the relay takes nothing else before them."""
        secret = {"invite": invite} if resume is None else {"resume": resume}
        hello = {"type": "hello", "protocol": 1, "app": self._app, **secret}
        try:
            async with asyncio.timeout(OPEN_S):
                self._socket = await self._session.ws_connect(
                    self._address,
                    heartbeat=HEARTBEAT_S,
                    compress=15,
                    max_msg_size=int(from_server.SERVER_MESSAGE_BYTES) + 1,
                )
        except aiohttp.ClientError as error:
            raise ConnectionError("the relay did not take the link") from error
        with __import__("contextlib").nullcontext():
            await _sent(self._live(), hello)
        async with asyncio.timeout(OPEN_S):
            while not isinstance(heard := await self._heard(), Welcome):
                pass
        return heard

    async def say(self, message: Mapping[str, object] | str) -> None:
        """After a failure, `messages` may still have the reason why the session ended.
        Cancel the wait once the link is over: a relay that does not read holds it."""
        socket, self._spoke = self._live(), True
        await _sent(socket, message)

    async def messages(self) -> AsyncGenerator[dict[str, Any]]:
        """Each message but a `welcome` and an `end`, until one of the two errors."""
        while True:
            if not isinstance(heard := await self._heard(), Welcome):
                yield heard

    async def end(self, reason: str) -> None:
        """Closes the link and, once the caps were said, ends the session: the relay
        takes no `end` before them. After a read of `messages` was cancelled, aiohttp
        does not wait for the relay, and the `end` may be lost."""
        goodbye = {"type": "end", "reason": reason}
        await self._leave(1000, goodbye if self._spoke and not self._code else None)

    async def close(self, code: int) -> None:
        """The code of what this PC could not read comes before the one given here."""
        await self._leave(code, None)

    async def _leave(self, code: int, goodbye: dict[str, str] | None) -> None:
        code = self._code = self._code or code
        if self._socket is None:
            return
        if self._leaving is None:
            self._leaving = asyncio.create_task(_left(self._socket, code, goodbye))
        try:
            await asyncio.shield(self._leaving)
        except asyncio.CancelledError:
            await asyncio.wait((self._leaving,))
            raise

    def _live(self) -> Dialed:
        if self._socket is None or self._code:
            raise ConnectionError("the link is over")
        return self._socket

    async def _heard(self) -> Welcome | dict[str, Any]:
        """aiohttp raises when it cannot answer a ping. What came after it is read."""
        socket, got = self._live(), None
        while got is None:
            with suppress(ConnectionError):
                got = await socket.receive()
        self._live()
        match got.data:
            case str(text):
                heard = FromServer.read(text)
            case bytes():
                heard = 4400
            case int(code) | aiohttp.WebSocketError(code=code):
                heard = code
            case _:
                heard = 1006
        match heard:
            case int():
                self._code, reason = heard, CLOSED_AS.get(heard)
            case {"type": "end"}:
                self._code, reason = 1000, heard["reason"]
            case _:
                return heard
        raise Refused(reason) if reason else ConnectionError("the link dropped")


async def _sent(socket: Dialed, message: Mapping[str, object] | str) -> None:
    """The sends that wait for a slow relay share one future of aiohttp, so a cancel
    that reached it would cancel them all."""
    text = message if isinstance(message, str) else json.dumps(message)
    await asyncio.shield(socket.send_str(text))


async def _left(socket: Dialed, code: int, goodbye: dict[str, str] | None) -> None:
    with suppress(OSError):
        if goodbye:
            await asyncio.wait_for(_sent(socket, goodbye), END_S)
    with suppress(OSError):
        await asyncio.wait_for(socket.close(code=code), CLOSE_S)
