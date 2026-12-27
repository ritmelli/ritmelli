"""In --mock, POST link/pass gives a single use of link/live on any port.
A page sends {"type": "hello", "protocol": 1, "pass": "mock-1"} and then only watches.
It hears caps, status and each state in order. A full outbox disconnects that page.
Unlike the hosted service, the mock keeps all tracks and their original references.
"""

import asyncio
import json
import weakref
from contextlib import ExitStack, suppress
from itertools import count

from aiohttp import WSCloseCode, WSMessage, WSMsgType, web

from ritmelli.features.mix.state import MixState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Constant, Role
from ritmelli.kernel.codec import Json, encode
from ritmelli.kernel.keeper import Keeper, Snapshot

HELLO = Constant(5, "s", why="A page says hello, or answers a close, in far less.")
STOP = Constant(0.5, "s", why="A page that reads takes the close in far less.")
BACKLOG = Constant(64, "messages", why="Allow a second of volume changes at 60 Hz.")
MAX_BYTES = 4096
INVALID = 4400
NOT_KNOWN = 4401
OTHER_PROTOCOL = 4426
CAPS: Json = {"type": "caps", "role": Role.REMOTE.value, "commands": []}
TRACK = ("ref", "title", "duration", "channel", "thumb", "tempo", "video", "similar")
ENTRY = (*TRACK, "qid", "album_title", "album_artist")


def _kept(whole: object, names: tuple[str, ...], /) -> dict[str, object]:
    return {name: getattr(whole, name) for name in names}


def _state(now: Snapshot, /) -> str:
    playback = now.state[PlaybackState]
    shown = {
        "playback": {
            "track": playback.track and _kept(playback.track, TRACK),
            "status": playback.status,
            "anchor": playback.anchor,
        },
        "queue": {"items": [_kept(e, ENTRY) for e in now.state[QueueState].items]},
        "mix": {"volume": now.state[MixState].volume},
    }
    return encode({"type": "state", "rev": now.rev, "state": shown, "age": None})


def _read(message: WSMessage, /) -> Json:
    said = None
    if message.type is WSMsgType.TEXT and len(message.data.encode()) <= MAX_BYTES:
        with suppress(ValueError, RecursionError):
            said = json.loads(message.data, parse_constant=int)
    return said


async def _sent(socket: web.WebSocketResponse, outbox: asyncio.Queue[str], /) -> None:
    with suppress(ConnectionError):
        while text := await outbox.get():
            await socket.send_str(text)


class PageLink:
    def __init__(self, keeper: Keeper, /) -> None:
        self._loop = asyncio.get_running_loop()
        self._numbers = count(1)
        self._passes: set[str] = set()
        self._pages = weakref.WeakKeyDictionary[web.WebSocketResponse, web.Request]()
        self._outboxes: dict[asyncio.Queue[str], web.Request] = {}
        self._listening = ExitStack()
        self._listening.callback(keeper.subscribe(self._changed))
        self._now = keeper.snapshot()
        self._stopped = 0

    def join(self, made: web.Application, /) -> None:
        made.router.add_post("/link/pass", self._give)
        made.router.add_get("/link/live", self._live)
        made.on_shutdown.append(self._end)

    def _changed(self, now: Snapshot, /) -> None:
        self._loop.call_soon_threadsafe(self._hear, now)

    def _hear(self, now: Snapshot, /) -> None:
        self._now = now
        if self._outboxes:
            text = _state(now)
            for outbox, page in self._outboxes.items():
                if outbox.qsize() < BACKLOG:
                    outbox.put_nowait(text)
                elif transport := page.transport:
                    transport.abort()

    async def _give(self, _: web.Request, /) -> web.Response:
        given = f"mock-{next(self._numbers)}"
        self._passes.add(given)
        return web.json_response({"pass": given})

    async def _live(self, request: web.Request, /) -> web.WebSocketResponse:
        limit = STOP if self._stopped else HELLO
        socket = web.WebSocketResponse(timeout=limit, max_msg_size=0)
        await socket.prepare(request)
        self._pages[socket] = request
        await socket.close(code=self._stopped or await self._greeted(socket))
        return socket

    async def _greeted(self, socket: web.WebSocketResponse, /) -> int:
        try:
            async with asyncio.timeout(HELLO):
                hello = _read(await socket.receive())
        except TimeoutError:
            return NOT_KNOWN
        match hello:
            case {"protocol": bool()}:
                return INVALID
            case {"type": "hello", "protocol": int(other)} if other != 1:
                return OTHER_PROTOCOL
            case {"type": "hello", "protocol": int(), "pass": str(given)}:
                if given not in self._passes:
                    return NOT_KNOWN
                self._passes.remove(given)
                return await self._served(socket)
            case _:
                return INVALID

    async def _served(self, socket: web.WebSocketResponse, /) -> int:
        outbox = asyncio.Queue[str]()
        outbox.put_nowait(encode(CAPS))
        outbox.put_nowait(encode({"type": "status", "is": "on"}))
        outbox.put_nowait(_state(self._now))
        self._outboxes[outbox] = self._pages[socket]
        sender = asyncio.create_task(_sent(socket, outbox))
        try:
            await socket.receive()
        finally:
            del self._outboxes[outbox]
            outbox.put_nowait("")
        await asyncio.wait([sender])
        return INVALID

    async def _end(self, _: web.Application, /) -> None:
        self._stopped = WSCloseCode.GOING_AWAY
        self._listening.close()
        pages = dict(self._pages)
        with suppress(TimeoutError):
            async with asyncio.timeout(STOP):
                await asyncio.gather(*(s.close(code=self._stopped) for s in pages))
        for transport in [r.transport for r in pages.values() if r.transport]:
            transport.abort()
