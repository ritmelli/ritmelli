import asyncio
import re
from collections.abc import Awaitable, Callable, Coroutine, Iterable, Mapping
from typing import Any

from aiohttp import ClientError

from ritmelli import diagnostics
from ritmelli.kernel import Constant
from ritmelli.ports.session.relink import LOST_S

REQUESTS_AT_ONCE = Constant(4, "requests", why="Each one can wait long on a search.")
OTHERS_AT_ONCE = Constant(8, "commands", why="The app answers most in milliseconds.")
REPLIES_KEPT = Constant(500, "replies", why="Bound each history of recent replies.")
valid_id = re.compile(r"[A-Za-z0-9_-]{1,64}").fullmatch
type Reply = dict[str, object]
type Post = Callable[[str, Mapping[str, object], str], Awaitable[Mapping[str, object]]]
type Say = Callable[[Mapping[str, object]], Coroutine[Any, Any, None]]
type Rev = Callable[[], int]
type Allows = Callable[[str], bool]


class Broken(ValueError):
    """The relay broke the protocol: the link closes with 4400."""


def _refused(key: str, rev: object, params: Mapping[str, object], /) -> Reply:
    return {"ok": False, "rev": rev, "error": {"key": key, "params": params}}


def _shown(answer: Mapping[str, Any], /) -> Reply:
    if answer["ok"]:
        return {"ok": True, "rev": answer["rev"], "data": answer["data"]}
    error = answer["error"]
    title = {name: each for name, each in error["params"].items() if name == "title"}
    return _refused(error["key"], answer["rev"], title)


def _keep(replies: dict[str, Reply], id_: str, reply: Reply, /) -> Reply:
    kept = replies[id_] = {"type": "reply", "id": id_, **reply}
    if len(replies) > REPLIES_KEPT:
        del replies[next(iter(replies))]
    return kept


class Commands:
    def __init__(self, post: Post, say: Say, rev: Rev, allows: Allows) -> None:
        self._post, self._say, self._rev, self._allows = post, say, rev, allows
        self._offered, self._running = frozenset[str](), dict[str, str]()
        self._ran, self._refusals = dict[str, Reply](), dict[str, Reply]()
        self._protected: dict[str, tuple[float, Reply]] = {}
        self._skips: dict[str, tuple[float, Reply]] = {}
        self._tasks, self._closed = set[asyncio.Task[None]](), False

    def allow(self, names: Iterable[str]) -> None:
        self._offered = frozenset(names)

    def take(self, message: Mapping[str, Any]) -> None:
        """When refusals fill the history, protect even unrecorded ids until quiet."""
        if self._closed:
            return
        match message:
            case {"id": str(id_), "name": str(name), "args": dict()} if valid_id(id_):
                args = message["args"]
            case _:
                raise Broken
        if id_ in self._running:
            return
        reply = self._ran.get(id_, self._refusals.get(id_))
        loop, due = asyncio.get_running_loop(), self._protected
        for saved in (self._skips, due):
            while (old := next(iter(saved), "")) and saved[old][0] < loop.time():
                del saved[old]
            reply = saved[id_][1] if id_ in saved else reply
        if reply is None and len(due) >= REPLIES_KEPT:
            first = next(iter(due))
            due[first] = loop.time() + LOST_S, due[first][1]
            reply = _keep({}, id_, _refused("session.too_many", self._rev(), {}))
        if reply is None and (key := self._refusal(name)) is not None:
            reply = _keep(self._refusals, id_, _refused(key, self._rev(), {}))
            due[id_] = loop.time() + LOST_S, reply
        work = self._ask(id_, name, args) if reply is None else self._say(reply)
        self._tasks.add(task := asyncio.Task(work, loop=loop, eager_start=True))
        task.add_done_callback(self._tasks.discard)

    async def close(self) -> None:
        self._closed = True
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def _refusal(self, name: str) -> str | None:
        if name not in self._offered:
            return "session.not_offered"
        request = name == "request"
        alike = [n for n in self._running.values() if (n == "request") is request]
        most = REQUESTS_AT_ONCE if request else OTHERS_AT_ONCE
        return None if len(alike) < most and self._allows(name) else "session.too_many"

    async def _ask(self, id_: str, name: str, args: Mapping[str, object]) -> None:
        self._running[id_] = name
        try:
            reply = _shown(await self._post(name, args, id_))
        except Exception as error:
            away = isinstance(error, OSError | ClientError)
            diagnostics.fault(error, name, expected=away)
            reply = _refused("session.app_away", self._rev(), {})
        finally:
            del self._running[id_]
        kept = _keep(self._ran, id_, reply)
        if not kept["ok"] or name == "skip":
            saved = self._skips if kept["ok"] else self._protected
            saved[id_] = asyncio.get_running_loop().time() + LOST_S, kept
        await self._say(kept)
