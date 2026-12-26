"""What a session may ask of the app. The child does not trust the relay: it checks each
command here, and refuses one that does not pass before the app hears of it. None waits
for its turn: one that ran after the relay gave up on it would change the song late."""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from typing import Any

from aiohttp import ClientError

from ritmelli import diagnostics
from ritmelli.kernel import Constant
from ritmelli.ports.session.cut import TEXT_MESSAGE_BYTES, with_cut_texts

REQUESTS_AT_ONCE = Constant(4, "requests", why="Each one can wait long on a search.")
OTHERS_AT_ONCE = Constant(8, "commands", why="The app answers most in milliseconds.")
REPLIES_KEPT = Constant(500, "replies", why="More than run while the relay resends.")
REPLIES_WAITING = Constant(100, "replies", why="A link that works keeps few waiting.")
REQUEST = "request"
ID = re.compile(r"[A-Za-z0-9_-]{1,64}")

type Reply = dict[str, object]
type Post = Callable[[str, Mapping[str, object], str], Awaitable[Mapping[str, object]]]
type Say = Callable[[Mapping[str, object]], Awaitable[None]]
type Rev = Callable[[], int]
type Allows = Callable[[str], bool]


class Broken(ValueError):
    """The relay broke the protocol: the link closes with 4400."""


class Clogged(ConnectionError):
    """The link takes no more replies: a drop, after which the relay sends again."""


def _read(message: Mapping[str, Any], /) -> tuple[str, str, Mapping[str, object]]:
    match message:
        case {"id": str(id_), "name": str(name), "args": dict()} if ID.fullmatch(id_):
            return id_, name, message["args"]
        case _:
            raise Broken


def _refused(key: str, rev: object, params: Mapping[str, object], /) -> Reply:
    return {"ok": False, "rev": rev, "error": {"key": key, "params": params}}


def _shown(answer: Mapping[str, Any], /) -> Reply:
    """The text and the other params of an error can name a folder of the person."""
    if answer["ok"]:
        return {"ok": True, "rev": answer["rev"], "data": answer["data"]}
    error = answer["error"]
    title = {name: each for name, each in error["params"].items() if name == "title"}
    return _refused(error["key"], answer["rev"], title)


def _cut(reply: Mapping[str, Any], /) -> Reply:
    if reply["ok"]:
        return {**reply, "data": with_cut_texts(reply["data"])}
    error = reply["error"]
    return {**reply, "error": {**error, "params": with_cut_texts(error["params"])}}


def _keep(replies: dict[str, Reply], id_: str, reply: Reply, /) -> Reply:
    """A reply too long for the server is cut before it is kept, so an id that comes
    again gets the same one."""
    whole: Reply = {"type": "reply", "id": id_, **reply}
    fits = len(json.dumps(whole)) < TEXT_MESSAGE_BYTES
    kept = replies[id_] = whole if fits else _cut(whole)
    if len(replies) > REPLIES_KEPT:
        del replies[next(iter(replies))]
    return kept


class Commands:
    """One for the whole child: it outlives a dropped link, so a command that the relay
    sends again gets the reply it missed, and does not run twice. What ran and what was
    refused here are kept apart, so no number of refusals makes a command run again."""

    def __init__(self, post: Post, say: Say, rev: Rev, allows: Allows) -> None:
        self._post, self._say, self._rev, self._allows = post, say, rev, allows
        self._offered: frozenset[str] = frozenset()
        self._running: dict[str, str] = {}
        self._ran: dict[str, Reply] = {}
        self._refusals: dict[str, Reply] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._waiting = 0
        self._closed = False

    def allow(self, names: Iterable[str]) -> None:
        self._offered = frozenset(names)

    def take(self, message: Mapping[str, object]) -> None:
        """The reply goes out by say. The id comes before the limits, or a command sent
        again after a drop would be refused as one too many. The task starts here, not
        in the next turn of the loop, so only a reply the link does not take waits."""
        if self._closed:
            return
        id_, name, args = _read(message)
        if id_ in self._running:
            return
        if self._waiting >= REPLIES_WAITING:
            raise Clogged
        reply = self._ran.get(id_, self._refusals.get(id_))
        if reply is None and (key := self._refusal(name)) is not None:
            reply = _keep(self._refusals, id_, _refused(key, self._rev(), {}))
        work = self._ask(id_, name, args) if reply is None else self._tell(reply)
        task = asyncio.Task(work, loop=asyncio.get_running_loop(), eager_start=True)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def close(self) -> None:
        self._closed = True
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def _refusal(self, name: str) -> str | None:
        """The pace comes last: to ask it spends it, and a refusal must spend none."""
        if name not in self._offered:
            return "session.not_offered"
        request = name == REQUEST
        alike = [n for n in self._running.values() if (n == REQUEST) is request]
        most = REQUESTS_AT_ONCE if request else OTHERS_AT_ONCE
        passes = len(alike) < most and self._allows(name)
        return None if passes else "session.too_many"

    async def _ask(self, id_: str, name: str, args: Mapping[str, object]) -> None:
        self._running[id_] = name
        try:
            reply = _shown(await self._post(name, args, id_))
        except Exception as error:
            away = isinstance(error, OSError | ClientError)
            diagnostics.fault(error, name, expected=away)
            reply = _refused("session.app_away", self._rev(), {})
        del self._running[id_]
        await self._tell(_keep(self._ran, id_, reply))

    async def _tell(self, reply: Reply) -> None:
        self._waiting += 1
        try:
            await self._say(reply)
        finally:
            self._waiting -= 1
