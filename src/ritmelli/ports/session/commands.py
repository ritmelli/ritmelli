"""What a session may ask of the app. This PC checks it, because it does not trust the
server. After a drop the server sends again, with the same id, what got no reply."""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from contextlib import suppress
from typing import Any

import aiohttp

from ritmelli import diagnostics
from ritmelli.kernel import Constant
from ritmelli.ports.session.cut import TEXT_MESSAGE_BYTES, with_cut_texts
from ritmelli.ports.session.relink import LOST_S

REQUESTS_AT_ONCE = Constant(4, "requests", why="Each one waits for a search.")
OTHERS_AT_ONCE = Constant(8, "commands", why="The app answers most of them at once.")
KEPT_S = Constant(LOST_S + 60, "s", why="A drop shows late, then lasts up to LOST_S.")
MOST_KEPT = Constant(20_000, "replies", why="Each takes memory. No call needs so many.")
REPLIES_WAITING = Constant(100, "replies", why="A link that works takes each one soon.")
ID = re.compile(r"[A-Za-z0-9_-]{1,64}")

type Post = Callable[[str, Mapping[str, Any], str], Awaitable[Mapping[str, Any]]]
type Say = Callable[[Mapping[str, object]], Awaitable[None]]


class Broken(ValueError):
    """The server broke the protocol: the link closes with 4400 and the session ends."""


class Clogged(ConnectionError):
    """The link takes no more replies. It has to drop, with the sends that wait in it.
    The session goes on."""


class Commands:
    """Lives as long as the session, over each of its links. `allows` is the pace."""

    def __init__(
        self,
        post: Post,
        say: Say,
        rev: Callable[[], int],
        allows: Callable[[str], bool],
    ) -> None:
        self._post, self._say = post, say
        self._rev, self._allows = rev, allows
        self._offered = frozenset[str]()
        self._running: dict[str, str] = {}
        self._kept: dict[str, Mapping[str, object]] = {}
        self._tasks = set[asyncio.Task[None]]()
        self._waiting = 0
        self._closed = False

    def allow(self, names: Iterable[str]) -> None:
        self._offered = frozenset(names)

    def take(self, message: Mapping[str, Any]) -> None:
        """No command waits for its turn: one that ran late would change the song after
        the people in the call gave up on it."""
        if self._closed:
            return
        match message:
            case {"id": str(id_), "name": str(name), "args": dict()}:
                if not ID.fullmatch(id_):
                    raise Broken
            case _:
                raise Broken
        if id_ in self._running:
            return
        if self._waiting >= REPLIES_WAITING:
            raise Clogged
        if id_ in self._kept:
            self._tell(self._kept[id_])
        elif len(self._kept) + len(self._running) >= MOST_KEPT:
            raise Broken
        elif refusal := self._refusal(name):
            self._answer(id_, self._refused(refusal))
        else:
            self._running[id_] = name
            self._follow(asyncio.create_task(self._ask(id_, name, message["args"])))

    async def close(self) -> None:
        self._closed = True
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def _refusal(self, name: str) -> str | None:
        """The pace comes last, so a command refused for another reason spends none."""
        if name not in self._offered:
            return "session.not_offered"
        asks = name == "request"
        alike = sum((each == "request") == asks for each in self._running.values())
        room = alike < (REQUESTS_AT_ONCE if asks else OTHERS_AT_ONCE)
        return None if room and self._allows(name) else "session.too_many"

    async def _ask(self, id_: str, name: str, args: Mapping[str, Any]) -> None:
        try:
            shown = _shown(await self._post(name, args, id_))
        except Exception as error:
            gone = isinstance(error, aiohttp.ClientError)
            diagnostics.fault(error, name, expected=gone)
            shown = self._refused("session.app_away")
        del self._running[id_]
        self._answer(id_, shown)

    def _refused(self, key: str) -> dict[str, object]:
        return {"ok": False, "rev": self._rev(), "error": {"key": key, "params": {}}}

    def _answer(self, id_: str, shown: Mapping[str, object]) -> None:
        whole = {"type": "reply", "id": id_, **shown}
        fits = len(json.dumps(whole)) < TEXT_MESSAGE_BYTES
        self._kept[id_] = whole if fits else _cut(whole)
        asyncio.get_running_loop().call_later(KEPT_S, self._kept.pop, id_)
        self._tell(self._kept[id_])

    def _tell(self, reply: Mapping[str, object]) -> None:
        """The send starts here, not a turn later: when many commands come together, as
        they may after a drop, only the replies that the link holds count as waiting."""
        loop = asyncio.get_running_loop()
        self._follow(asyncio.Task(self._send(reply), loop=loop, eager_start=True))

    async def _send(self, reply: Mapping[str, object]) -> None:
        self._waiting += 1
        try:
            with suppress(OSError):
                await self._say(reply)
        finally:
            self._waiting -= 1

    def _follow(self, task: asyncio.Task[None]) -> None:
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


def _shown(answer: Mapping[str, Any]) -> dict[str, object]:
    """Of an error, only its key and the title of the song go out. Its text and its
    other params can show a folder of this PC."""
    said = {"ok": answer["ok"], "rev": answer["rev"]}
    if answer["ok"]:
        return {**said, "data": answer["data"]}
    error = answer["error"]
    title = {name: each for name, each in error["params"].items() if name == "title"}
    return {**said, "error": {"key": error["key"], "params": title}}


def _cut(reply: Mapping[str, Any]) -> dict[str, object]:
    """A title is always at the first level of the data or of the params."""
    if reply["ok"]:
        return {**reply, "data": with_cut_texts(reply["data"])}
    error = reply["error"]
    return {**reply, "error": {**error, "params": with_cut_texts(error["params"])}}
