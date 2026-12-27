"""Sends the voice of a session to the relay, on a link of its own. It opens one link,
and says when another may open. The wait and the next try are for its caller."""

import asyncio
from asyncio import sleep
from collections.abc import Callable
from contextlib import suppress
from typing import Literal, Protocol

import aiohttp
from aiohttp import ClientWebSocketResponse as Dialed
from aiohttp import WSMsgType

from ritmelli.kernel import Constant

SEND_EVERY_S = Constant(0.02, "s", why="As long as one frame, so none waits here.")
TURNS_PER_PING = Constant(50, "turns", why="About 1 s, so a stall queues little.")
HEARTBEAT_S = Constant(10.0, "s", why="A silent relay would hold the voice for good.")
OPEN_S = Constant(10.0, "s", why="The relay reaches the call before it answers.")
CLOSE_S = Constant(1.0, "s", why="The goodbye shows the part was read. The app waits.")
RELAY_BYTES = Constant(1024, "bytes", why="The relay says only goodbye here.")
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
        the session, or never. Cancelled, it sends a part and says goodbye first, also
        when it is cancelled again meanwhile. The error of a refused link never leaves
        here: its repr shows the resume."""
        try:
            async with asyncio.timeout(OPEN_S):
                socket = await self._session.ws_connect(
                    self._address,
                    headers={"Authorization": f"Bearer {resume}"},
                    autoping=False,
                    heartbeat=HEARTBEAT_S,
                    max_msg_size=int(RELAY_BYTES) + 1,
                )
            opened()
            return await _carried(socket, frames)
        except aiohttp.WSServerHandshakeError as refused:
            return "next_link" if refused.status == OLD_RESUME else "again"
        except (aiohttp.ClientError, TimeoutError):
            return "again"


async def _carried(socket: Dialed, frames: Frames) -> After:
    """The end is a task apart, so a cancel waits for it and is raised after it."""
    loop, cancel = asyncio.get_running_loop(), None
    heard = asyncio.Event()
    answer = loop.create_task(_answer(socket, heard))
    try:
        await _send(socket, frames, answer, heard)
    finally:
        ending = asyncio.Task(_end(socket, frames, answer), loop=loop, eager_start=True)
        while not ending.done():
            try:
                await asyncio.shield(ending)
            except asyncio.CancelledError as asked:
                cancel = asked
        if cancel:
            raise cancel
    return "again" if answer.cancelled() else answer.result()


async def _send(
    socket: Dialed, frames: Frames, answer: asyncio.Task[After], heard: asyncio.Event
) -> None:
    """A cancel of `run` lands in the sleep or in the wait for `heard`, before the next
    `due`. Nothing waits after `due`, so what goes out is still due. Past a ping that
    the relay did not hear, only the sound of its second is asked for, so a stall queues
    little. The answer ends this, also when a send waits. A lost link is for the answer
    to tell."""

    def stop(_: object) -> None:
        with suppress(RuntimeError):
            sending.reschedule(asyncio.get_running_loop().time())

    with suppress(ConnectionError, TimeoutError):
        async with asyncio.timeout(None) as sending:
            answer.add_done_callback(stop)
            while True:
                heard.clear()
                await socket.ping(b"heard")
                for _ in range(int(TURNS_PER_PING)):
                    await sleep(SEND_EVERY_S)
                    if sound := frames.due():
                        await socket.send_bytes(sound)
                await heard.wait()


async def _end(socket: Dialed, frames: Frames, answer: asyncio.Task[After]) -> None:
    """One limit for all of it. `close` leaves the goodbye to the answer when something
    of the relay comes in the same pass. Past the limit, nothing waits for the relay."""
    try:
        with suppress(TimeoutError):
            async with asyncio.timeout(CLOSE_S):
                with suppress(ConnectionError):
                    await socket.send_bytes(frames.part())
                await socket.close()
                await asyncio.gather(answer, return_exceptions=True)
    finally:
        answer.cancel()
        await socket.close()


async def _answer(socket: Dialed, heard: asyncio.Event) -> After:
    """The code comes from the goodbye: `close_code` loses it if the relay hangs up. A
    pong with no text answers the heartbeat, not `_send`. Ours fails if the relay hung
    up, with its goodbye still to read."""
    kept = WSMsgType.TEXT, WSMsgType.BINARY, WSMsgType.PING, WSMsgType.PONG
    while (said := await socket.receive()).type in kept:
        if said.type is WSMsgType.PING:
            with suppress(ConnectionError):
                await socket.pong(said.data)
        elif said.type is WSMsgType.PONG and said.data:
            heard.set()
    return "never" if said.data == REFUSED else "again"
