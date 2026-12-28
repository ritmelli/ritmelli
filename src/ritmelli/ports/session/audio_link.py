"""Send whole audio frames on a separate link. The caller waits and tries again."""

import asyncio
from asyncio import sleep
from collections.abc import Callable
from contextlib import suppress
from typing import Literal, Protocol

import aiohttp
from aiohttp import ClientWebSocketResponse as Dialed
from aiohttp import WSMsgType

from ritmelli.kernel import Constant
from ritmelli.ports.session.outbound import Socket

SEND_EVERY_S = Constant(0.02, "s", why="As long as one frame, so none waits here.")
OPEN_S = Constant(10.0, "s", why="The relay reaches the call before it answers.")
CLOSE_S = Constant(1.0, "s", why="The goodbye shows the part was read. The app waits.")
RELAY_BYTES = Constant(1024, "bytes", why="The relay says only goodbye here.")
OLD_RESUME = 401
REFUSED = 4400

After = Literal["again", "next_link", "never"]


class Frames(Protocol):
    def part(self) -> bytes: ...
    def due(self) -> bytes: ...


class AudioLink:
    def __init__(self, relay: str, session: aiohttp.ClientSession) -> None:
        self._session, self._address = session, f"{relay}/session/v1/audio"

    async def run(
        self, resume: str, frames: Frames, opened: Callable[[], None]
    ) -> After:
        """Keep handshake errors here because their repr shows the resume."""
        try:
            async with asyncio.timeout(OPEN_S):
                socket = await self._session.ws_connect(
                    self._address,
                    headers={"Authorization": f"Bearer {resume}"},
                    autoclose=False,
                    autoping=False,
                    max_msg_size=int(RELAY_BYTES) + 1,
                )
            opened()
            return await _carried(socket, frames)
        except aiohttp.WSServerHandshakeError as refused:
            return "next_link" if refused.status == OLD_RESUME else "again"
        except (aiohttp.ClientError, TimeoutError):
            return "again"


async def _carried(socket: Dialed, frames: Frames) -> After:
    def stop(_: object) -> None:
        with suppress(RuntimeError):
            sending.reschedule(loop.time())

    loop, cancel = asyncio.get_running_loop(), None
    pings: list[bytes] = []
    answer = loop.create_task(_answer(socket, pings))
    try:
        with suppress(ConnectionError, TimeoutError, aiohttp.ClientError):
            async with asyncio.timeout(None) as sending:
                answer.add_done_callback(stop)
                while True:
                    await sleep(SEND_EVERY_S)
                    if answer.done():
                        break
                    if pings:
                        await socket.pong(pings.pop())
                    elif sound := frames.due():
                        await socket.send_bytes(sound)
    finally:
        ending = asyncio.Task(_end(socket, frames, answer), loop=loop, eager_start=True)
        while not ending.done():
            try:
                await asyncio.shield(ending)
            except asyncio.CancelledError as asked:
                cancel = asked
        if cancel:
            raise cancel
    after = "again" if answer.cancelled() else answer.result()
    match socket:
        case Socket(close_code=aiohttp.WSCloseCode.ABNORMAL_CLOSURE):
            code = await socket.queued_goodbye()
        case _:
            code = socket.close_code
    return "never" if code == REFUSED else after


async def _end(socket: Dialed, frames: Frames, answer: asyncio.Task[After]) -> None:
    """One deadline to discard untranscribed speech with PART and say goodbye."""
    with suppress(TimeoutError):
        try:
            async with asyncio.timeout(CLOSE_S):
                with suppress(ConnectionError):
                    part = frames.part()
                    if socket.close_code is None:
                        await socket.send_bytes(part)
                await socket.close()
        finally:
            answer.cancel()
            await asyncio.gather(answer, return_exceptions=True)
            async with asyncio.timeout(0):
                await socket.close()


async def _answer(socket: Dialed, pings: list[bytes]) -> After:
    """Only the sender writes. It owes a pong for the latest ping."""
    async for said in socket:
        if said.type == WSMsgType.PING:
            pings[:] = [said.data]
    return "never" if socket.close_code == REFUSED else "again"
