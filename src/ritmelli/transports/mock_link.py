"""The page link of --mock: what a hosted page and the app say to each other, through
link/. Every port answers it, and a pass from one port opens a socket on any of them.

POST link/pass gives {"pass": "mock-1"}, then mock-2 and so on. Each opens one socket.
GET link/live is a WebSocket with one JSON object in each message. The page says
{"type": "hello", "protocol": 1, "pass": "mock-1"} first, and then hears, in this order:
- {"type": "caps", "role": "remote", "commands": []}, once. commands is empty because
  this link takes no command.
- {"type": "status", "is": "on"}, once.
- {"type": "state", "rev": 3, "state": {...}, "age": null}, and one more at each change
  of the app, also when nothing the page sees changed. age is always null.

The state holds only playback.track, playback.status, playback.anchor, queue.items and
mix.volume. The track holds only ref, title, duration, channel, thumb, tempo, video and
similar, and an item of the queue also qid, album_title and album_artist. The server of
a hosted page sends a track that may not be from YouTube with the title Link, a digest
for its ref and no channel, thumb, video or album, and puts a digest in place of any
other ref with an address. This link does neither.

The socket closes with 4400 on a hello that is not valid, on a message over 4 KiB and on
any message after the hello, with 4401 on a pass that is wrong or used or when no hello
comes in 5 s, with 4426 on another protocol, and with 1001 when the app stops.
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

HELLO = Constant(5, "s", why="A page says hello as soon as its socket opens.")
MAX_BYTES = 4096
INVALID = 4400
NOT_KNOWN = 4401
OTHER_PROTOCOL = 4426
CAPS: Json = {"type": "caps", "role": Role.REMOTE.value, "commands": []}
TRACK = ("ref", "title", "duration", "channel", "thumb", "tempo", "video", "similar")
ENTRY = (*TRACK, "qid", "album_title", "album_artist")

type Outbox = asyncio.Queue[str]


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


class PageLink:
    def __init__(self, keeper: Keeper, /) -> None:
        self._loop = asyncio.get_running_loop()
        self._numbers = count(1)
        self._passes: set[str] = set()
        self._sockets: weakref.WeakSet[web.WebSocketResponse] = weakref.WeakSet()
        self._senders: dict[Outbox, asyncio.Task[None]] = {}
        self._listening = ExitStack()
        self._listening.callback(keeper.subscribe(self._changed))
        self._now = keeper.snapshot()

    def join(self, made: web.Application, /) -> None:
        made.router.add_post("/link/pass", self._give)
        made.router.add_get("/link/live", self._live)
        made.on_shutdown.append(self._end)

    def _changed(self, now: Snapshot, /) -> None:
        self._loop.call_soon_threadsafe(self._hear, now)

    def _hear(self, now: Snapshot, /) -> None:
        self._now = now
        if self._senders:
            text = _state(now)
            for outbox in self._senders:
                outbox.put_nowait(text)

    async def _give(self, _: web.Request, /) -> web.Response:
        given = f"mock-{next(self._numbers)}"
        self._passes.add(given)
        return web.json_response({"pass": given})

    async def _live(self, request: web.Request, /) -> web.WebSocketResponse:
        socket = web.WebSocketResponse(max_msg_size=0)
        await socket.prepare(request)
        self._sockets.add(socket)
        await socket.close(code=await self._greeted(socket))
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
        self._senders[outbox] = asyncio.create_task(self._sent(socket, outbox))
        try:
            await socket.receive()
        finally:
            outbox.put_nowait("")
        return INVALID

    async def _sent(self, socket: web.WebSocketResponse, outbox: Outbox, /) -> None:
        with suppress(ConnectionError):
            while text := await outbox.get():
                await socket.send_str(text)
        del self._senders[outbox]

    async def _end(self, _: web.Application, /) -> None:
        self._listening.close()
        for socket in [*self._sockets]:
            await socket.close(code=WSCloseCode.GOING_AWAY)
