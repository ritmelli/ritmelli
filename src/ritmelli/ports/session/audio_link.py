"""Send whole audio frames on a separate link. The caller waits and tries again."""

import asyncio
from asyncio import CancelledError, Task, shield, sleep, timeout
from collections.abc import Callable
from contextlib import suppress
from itertools import count
from typing import Literal, Protocol

import aiohttp
from aiohttp import ClientWebSocketResponse as Dialed

from ritmelli.kernel import Constant
from ritmelli.ports.session.outbound import Socket

SEND_EVERY_S = Constant(0.02, "s", why="As long as one frame, so none waits here.")
TURNS_PER_PING = Constant(50, "turns", why="About 1 s, so a stall queues little.")
HEARTBEAT_S = Constant(10.0, "s", why="A silent relay would hold the voice for good.")
OPEN_S = Constant(10.0, "s", why="The relay reaches the call before it answers.")
CLOSE_S = Constant(1.0, "s", why="The goodbye shows the part was read. The app waits.")
RELAY_BYTES = Constant(1024, "bytes", why="The relay sends no text or sound here.")
OLD_RESUME = 401
REFUSED = 4400
Opened = Callable[[], None]
After = Literal["again", "next_link", "never"]


class Frames(Protocol):
    def part(self) -> bytes: ...
    def due(self) -> bytes: ...


class AudioLink:
    def __init__(self, relay: str, session: aiohttp.ClientSession) -> None:
        self._session, self._address = session, f"{relay}/session/v1/audio"

    async def run(self, resume: str, frames: Frames, opened: Opened) -> After:
        try:
            async with timeout(OPEN_S):
                socket = await self._session.ws_connect(
                    self._address,
                    headers={"Authorization": f"Bearer {resume}"},
                    autoclose=False,
                    autoping=False,
                    heartbeat=HEARTBEAT_S,
                    max_msg_size=int(RELAY_BYTES) + 1,
                )
        except aiohttp.WSServerHandshakeError as refused:
            return "next_link" if refused.status == OLD_RESUME else "again"
        except (aiohttp.ClientError, TimeoutError):
            return "again"
        opened()
        return await _carried(socket, frames)


async def _carried(socket: Dialed, frames: Frames) -> After:
    async def listen() -> int | None:
        await _receive(socket, pings, heard)
        with suppress(RuntimeError):
            sending.reschedule(loop.time())
        return socket.close_code

    loop = asyncio.get_running_loop()
    pings: list[bytes] = []
    (heard := asyncio.Event()).set()
    answer = loop.create_task(listen())
    try:
        with suppress(ConnectionError, TimeoutError, aiohttp.ClientError):
            async with timeout(None) as sending:
                for turn in count():
                    if turn % TURNS_PER_PING == 0:
                        await heard.wait()
                        heard.clear()
                        await socket.ping(b"heard")
                    await sleep(SEND_EVERY_S)
                    if answer.done():
                        break
                    if pings:
                        await socket.pong(pings.pop())
                    elif sound := frames.due():
                        await socket.send_bytes(sound)
    finally:
        ending = Task(_end(socket, frames, answer), loop=loop, eager_start=True)
        try:
            await shield(ending)
        except CancelledError:
            while not ending.done():
                with suppress(CancelledError):
                    await shield(ending)
            raise
    return ending.result()


async def _receive(socket: Dialed, pings: list[bytes], heard: asyncio.Event) -> None:
    async for msg in socket:
        if msg.type == aiohttp.WSMsgType.PING:
            pings[:] = [msg.data]
        elif msg.type == aiohttp.WSMsgType.PONG and msg.data:
            heard.set()


async def _end(socket: Dialed, frames: Frames, answer: Task[int | None]) -> After:
    try:
        with suppress(TimeoutError):
            async with timeout(CLOSE_S):
                with suppress(ConnectionError):
                    part = frames.part()
                    if socket.close_code is None:
                        await socket.send_bytes(part)
                await socket.close()
                await asyncio.wait((answer,))
    finally:
        answer.cancel()
        await asyncio.gather(answer, return_exceptions=True)
        code, reply = None, None if answer.cancelled() else answer.result()
        with suppress(Exception):
            async with timeout(0):
                await socket.close()
                match socket:
                    case Socket(close_code=aiohttp.WSCloseCode.ABNORMAL_CLOSURE):
                        code = await socket.goodbye()
                    case _:
                        code = socket.close_code
    return "never" if REFUSED in (code, reply) else "again"
