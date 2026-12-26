"""The page link of --mock: what a hosted page and the app say to each other. On any
port, POST link/pass gives {"pass": "mock-1"}, which opens one link/live, a WebSocket
with one JSON object in each message. The page says {"type": "hello", "protocol": 1,
"pass": "mock-1"} within HELLO. It hears CAPS, {"type": "status", "is": "on"} and the
state, and one more state at each change of the app, also when nothing it sees changed.
The track holds only TRACK, and an item of the queue only ENTRY. Unlike the server of a
hosted page, it hides no track that may not be from YouTube and no address in a ref.
The age is how many seconds ago the song, the status or the anchor last changed, or null
before the first change. A {"type": "beat"} comes every BEAT.

The page asks with {"type": "command", "id": "7", "name": "skip", "args": {}}, and only
it hears {"type": "reply", "id": "7", "ok": true, "rev": 4, "data": {...}}, or ok false
and the error of the app, with key, params and text. The link itself refuses a name that
is not in COMMANDS with the key link.not_allowed, and any other while the status is not
on, with link.host_away or link.no_session. The text is then the key too, and params is
{"detail": "no answer"}. While the status is not on, the rev of a refusal is -1.

POST link/api/command/<name>, on any port, plays the other end for all of them. After
away the status is host_away, after leave it is no_session, and no state comes until
back. drop closes every socket, and a new pass opens the link again.

The server of a hosted page sends a state only when what the page sees changed, so a
page cannot wait for one with the rev of its reply. Its age can be null again after
host_away or no_session. It also refuses a command that comes too fast, with
link.slow_down, and args it does not take, with link.not_allowed. Of data it sends only
outcome, title and position, and of an error of the app only the key and the title, with
the text and the detail of a refusal.

The socket closes with 4400 on a hello that is not valid, a message over MAX_BYTES or
one after the hello that is no command, with 4401 on a wrong or used pass or no hello in
time, with 4426 on another protocol, and with 1001 on drop or when the app stops, or
1006 when a state was on its way.
"""

import asyncio
import json
import uuid
import weakref
from collections.abc import Collection
from contextlib import ExitStack, suppress
from itertools import count

from aiohttp import WSCloseCode, WSMessage, WSMsgType, web

from ritmelli.features.mix.state import MixState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Constant, Message, Role
from ritmelli.kernel.codec import Json, encode
from ritmelli.kernel.keeper import Keeper, Reply, Snapshot

HELLO = Constant(5, "s", why="A page says hello as soon as its socket opens.")
BEAT = Constant(20, "s", why="A page gives up on a socket after 45 s of silence.")
MAX_BYTES = 4096
INVALID = 4400
NOT_KNOWN = 4401
OTHER_PROTOCOL = 4426
COMMANDS = "pause resume skip previous volume play_queued remove move request".split()
CAPS: Json = {"type": "caps", "role": Role.REMOTE.value, "commands": [*COMMANDS]}
STATUS = {"away": "host_away", "leave": "no_session", "back": "on"}
TRACK = ("ref", "title", "duration", "channel", "thumb", "tempo", "video", "similar")
ENTRY = (*TRACK, "qid", "album_title", "album_artist")

type Outbox = asyncio.Queue[str]


def _kept(whole: object, names: tuple[str, ...], /) -> dict[str, object]:
    return {name: getattr(whole, name) for name in names}


def _state(now: Snapshot, age: float | None, /) -> str:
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
    return encode({"type": "state", "rev": now.rev, "state": shown, "age": age})


def _deck(now: Snapshot, /) -> tuple[object, ...]:
    playback = now.state[PlaybackState]
    song = playback.track and playback.track.ref.partition(":")[2]
    return song, playback.status, playback.anchor


def _reply(asked: str, reply: Reply, /) -> str:
    ok = reply.error is None
    said = {"data": reply.result} if ok else {"error": reply.error}
    return encode({"type": "reply", "id": asked, "ok": ok, "rev": reply.rev, **said})


def _read(message: WSMessage, /) -> Json:
    said = None
    if message.type is WSMsgType.TEXT and len(message.data.encode()) <= MAX_BYTES:
        with suppress(ValueError, RecursionError):
            said = json.loads(message.data, parse_constant=int)
    return said


class PageLink:
    def __init__(self, keeper: Keeper, /) -> None:
        self._keeper = keeper
        self._loop = asyncio.get_running_loop()
        self._numbers = count(1)
        self._passes: set[str] = set()
        self._sockets: weakref.WeakSet[web.WebSocketResponse] = weakref.WeakSet()
        self._senders: dict[Outbox, asyncio.Task[None]] = {}
        self._status = "on"
        self._since: float | None = None
        self._listening = ExitStack()
        self._listening.callback(keeper.subscribe(self._changed))
        self._now = keeper.snapshot()
        self._stopped = 0

    def join(self, made: web.Application, /) -> None:
        made.router.add_post("/link/pass", self._give)
        made.router.add_get("/link/live", self._live)
        played = "/link/api/command/{name:away|leave|back|drop}"
        made.router.add_post(played, self._play)
        made.on_shutdown.append(self._end)

    def _changed(self, now: Snapshot, /) -> None:
        self._loop.call_soon_threadsafe(self._hear, now)

    def _hear(self, now: Snapshot, /) -> None:
        if _deck(now) != _deck(self._now):
            self._since = self._loop.time()
        self._now = now
        self._show(self._senders)

    def _show(self, outboxes: Collection[Outbox], /) -> None:
        if outboxes and self._status == "on":
            age = None if self._since is None else self._loop.time() - self._since
            text = _state(self._now, age)
            for outbox in outboxes:
                outbox.put_nowait(text)

    def _say(self, outboxes: Collection[Outbox], /) -> None:
        text = encode({"type": "status", "is": self._status})
        for outbox in outboxes:
            outbox.put_nowait(text)
        self._show(outboxes)

    async def _give(self, _: web.Request, /) -> web.Response:
        given = f"mock-{next(self._numbers)}"
        self._passes.add(given)
        return web.json_response({"pass": given})

    async def _live(self, request: web.Request, /) -> web.WebSocketResponse:
        socket = web.WebSocketResponse(max_msg_size=0)
        await socket.prepare(request)
        self._sockets.add(socket)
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
        self._say([outbox])
        self._senders[outbox] = sender = asyncio.create_task(self._sent(socket, outbox))
        try:
            while True:
                match _read(await socket.receive()):
                    case {
                        "type": "command",
                        "id": str(id_),
                        "name": str(name),
                        "args": dict(args),
                    }:
                        self._ask(outbox, id_, name, args)
                    case _:
                        break
        finally:
            outbox.put_nowait("")
        await asyncio.wait([sender])
        return INVALID

    async def _sent(self, socket: web.WebSocketResponse, outbox: Outbox, /) -> None:
        due = self._loop.time() + BEAT
        with suppress(ConnectionError):
            while True:
                try:
                    async with asyncio.timeout_at(due):
                        text = await outbox.get()
                except TimeoutError:
                    due += BEAT
                    text = encode({"type": "beat"})
                if not text:
                    break
                await socket.send_str(text)
        del self._senders[outbox]

    def _ask(
        self, outbox: Outbox, id_: str, name: str, args: dict[str, Json], /
    ) -> None:
        if name in COMMANDS and self._status == "on":
            reply = self._keeper.submit(name, args, Role.REMOTE, uuid.uuid4().hex)
            asyncio.wrap_future(reply).add_done_callback(
                lambda done: outbox.put_nowait(_reply(id_, done.result()))
            )
        else:
            rev = self._now.rev if self._status == "on" else -1
            key = f"link.{self._status if name in COMMANDS else 'not_allowed'}"
            error = Message(key, {"detail": "no answer"}, key)
            outbox.put_nowait(_reply(id_, Reply(rev, None, error)))

    async def _play(self, request: web.Request, /) -> web.Response:
        name = request.match_info["name"]
        if name == "drop":
            await self._drop()
        elif STATUS[name] != self._status:
            self._status = STATUS[name]
            self._say(self._senders)
        return web.Response()

    async def _drop(self) -> None:
        for socket in [*self._sockets]:
            await socket.close(code=WSCloseCode.GOING_AWAY)

    async def _end(self, _: web.Application, /) -> None:
        self._stopped = WSCloseCode.GOING_AWAY
        self._listening.close()
        await self._drop()
