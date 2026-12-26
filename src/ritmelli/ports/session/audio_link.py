"""Sends the voice of a session to the relay, on a link of its own. It opens one link,
and says when another may open. The wait and the next try are for its caller."""

import asyncio
from asyncio import sleep
from collections.abc import Callable
from contextlib import suppress
from typing import Literal, Protocol

import aiohttp
from aiohttp import ClientWebSocketResponse, WSMsgType

from ritmelli.kernel import Constant

SEND_EVERY_S = Constant(
    0.02, "s", why="As long as one frame of the voice, so none waits here for the next."
)
SENDS_PER_PING = Constant(
    50, "sends", why="One second. A stalled send alone queues a minute of voice."
)
OPEN_S = Constant(
    10.0, "s", why="The relay reaches the call first, and a lost answer gives no error."
)
CLOSE_S = Constant(
    1.0, "s", why="The goodbye shows the last part was read. A closing app waits too."
)
RELAY_BYTES = Constant(
    1024, "bytes", why="The relay says only goodbye here. A longer message is not kept."
)
OLD_RESUME = 401
REFUSED = 4400

After = Literal["again", "next_link", "never"]


class Frames(Protocol):
    """`part` is the frame that tells the relay to drop the speech that is not text yet.
    `due` is the whole frames to send now, in one message, or nothing."""

    def part(self) -> bytes: ...
    def due(self) -> bytes: ...


class AudioLink:
    def __init__(self, relay: str, session: aiohttp.ClientSession) -> None:
        self._address = f"{relay}/session/v1/audio"
        self._session = session

    async def run(
        self, resume: str, frames: Frames, opened: Callable[[], None]
    ) -> After:
        """When another link may open: after a wait, with the resume of the next link of
        the session, or never. Cancelled, it sends a part and says goodbye first. The
        error of a refused link never leaves here: its repr shows the resume."""
        try:
            async with asyncio.timeout(OPEN_S):
                socket = await self._session.ws_connect(
                    self._address,
                    headers={"Authorization": f"Bearer {resume}"},
                    autoping=False,
                    max_msg_size=int(RELAY_BYTES) + 1,
                )
            opened()
            return await _carried(socket, frames)
        except aiohttp.WSServerHandshakeError as refused:
            return "next_link" if refused.status == OLD_RESUME else "again"
        except (aiohttp.ClientError, TimeoutError):
            return "again"


async def _carried(socket: ClientWebSocketResponse, frames: Frames) -> After:
    heard = asyncio.Event()
    answer = asyncio.create_task(_answer(socket, heard))
    sending = asyncio.create_task(_send(socket, frames, heard))
    try:
        await asyncio.wait((answer, sending), return_when=asyncio.FIRST_COMPLETED)
    finally:
        sending.cancel()
        await asyncio.wait((sending,))
        with suppress(TimeoutError):
            async with asyncio.timeout(CLOSE_S):
                await socket.close()
    sending.result()
    return await answer


async def _send(
    socket: ClientWebSocketResponse, frames: Frames, heard: asyncio.Event
) -> None:
    """Nothing waits between `due` and the send, so what goes out is still due. No sound
    is asked for past a ping that the relay did not hear, so a stall queues little. A
    lost link is for the answer to tell."""
    with suppress(ConnectionError):
        try:
            while True:
                heard.clear()
                await socket.ping()
                for _ in range(int(SENDS_PER_PING)):
                    if sound := frames.due():
                        await socket.send_bytes(sound)
                    await sleep(SEND_EVERY_S)
                await heard.wait()
        finally:
            await socket.send_bytes(frames.part())


async def _answer(socket: ClientWebSocketResponse, heard: asyncio.Event) -> After:
    """The code comes from the goodbye itself: `close_code` loses it when the relay
    hangs up at once."""
    kept = WSMsgType.TEXT, WSMsgType.BINARY, WSMsgType.PING, WSMsgType.PONG
    while (said := await socket.receive()).type in kept:
        if said.type is WSMsgType.PING:
            await socket.pong(said.data)
        elif said.type is WSMsgType.PONG:
            heard.set()
    return "never" if said.data == REFUSED else "again"
