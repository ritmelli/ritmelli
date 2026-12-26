"""What a session may ask of the app. The child does not trust the relay: it checks each
command here, and refuses one that does not pass before the app hears of it. None waits
for its turn: one that ran after the relay gave up on it would change the song late."""

import asyncio
import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from typing import Any

from aiohttp import ClientError

from ritmelli import diagnostics
from ritmelli.kernel import Constant

COMMANDS_PER_SECOND = Constant(10, "commands", why="Many people drag one volume.")
COMMAND_BURST = Constant(40, "commands", why="A few drags may start together.")
REQUESTS_PER_MINUTE = Constant(
    4, "requests", why="YouTube refused most audio addresses asked 8 to 12 s apart."
)
REQUEST_BURST = Constant(6, "requests", why="A group asks for its first songs at once.")
SONG_CHANGES_PER_MINUTE = Constant(
    10, "changes", why="It can ask YouTube for an audio address, even when skipped."
)
SONG_CHANGE_BURST = Constant(5, "changes", why="A person skips a few in a row.")
REQUESTS_AT_ONCE = Constant(
    4, "requests", why="Each one waits on a search, so they have a count of their own."
)
OTHERS_AT_ONCE = Constant(
    8, "commands", why="The app answers most in milliseconds, so few run at one time."
)
REPLIES_KEPT = Constant(
    500, "replies", why="More than go through while the relay still sends one again."
)
MINUTE = 60
REQUEST = "request"
SONG_CHANGES = ("skip", "previous", "play", "play_queued", "resume")
ID = re.compile(r"[A-Za-z0-9_-]{1,64}")

type Reply = dict[str, object]
type Post = Callable[[str, Mapping[str, object], str], Awaitable[Mapping[str, object]]]
type Say = Callable[[Mapping[str, object]], Awaitable[None]]


class Broken(ValueError):
    """The relay broke the protocol: the link closes with 4400."""


class Pace:
    """Lets a burst through, and then one more each time that `seconds` go by."""

    def __init__(self, burst: float, seconds: float, now: Callable[[], float]) -> None:
        self._burst, self._seconds, self._now = burst, seconds, now
        self.left, self._at = burst, now()

    def ready(self) -> bool:
        now = self._now()
        self.left = min(self._burst, self.left + (now - self._at) / self._seconds)
        self._at = now
        return self.left >= 1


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


class Commands:
    """One for the whole child: it outlives a dropped link, so a command that the relay
    sends again gets the reply it missed, and does not run twice."""

    def __init__(
        self, post: Post, say: Say, rev: Callable[[], int], now: Callable[[], float]
    ) -> None:
        self._post, self._say, self._rev = post, say, rev
        self._offered: frozenset[str] = frozenset()
        self._running: dict[str, str] = {}
        self._replies: dict[str, Reply] = {}
        self._tasks: set[asyncio.Future[None]] = set()
        self._every = Pace(COMMAND_BURST, 1 / COMMANDS_PER_SECOND, now)
        requests = Pace(REQUEST_BURST, MINUTE / REQUESTS_PER_MINUTE, now)
        changes = Pace(SONG_CHANGE_BURST, MINUTE / SONG_CHANGES_PER_MINUTE, now)
        self._paces = {REQUEST: requests, **dict.fromkeys(SONG_CHANGES, changes)}

    def allow(self, names: Iterable[str]) -> None:
        self._offered = frozenset(names)

    def take(self, message: Mapping[str, object]) -> None:
        """Returns at once: the reply goes out by say. It looks for the id first, or a
        command sent again after a drop would be refused as one too many."""
        id_, name, args = _read(message)
        if id_ in self._running:
            return
        reply = self._replies.get(id_)
        if reply is None and (key := self._refusal(name)) is not None:
            reply = self._keep(id_, _refused(key, self._rev(), {}))
        if reply is None:
            self._running[id_] = name
            work = self._ask(id_, name, args)
        else:
            work = self._say(reply)
        task = asyncio.ensure_future(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def _refusal(self, name: str) -> str | None:
        if name not in self._offered:
            return "session.not_offered"
        own, request = self._paces.get(name), name == REQUEST
        paces = [self._every] if own is None else [self._every, own]
        alike = [n for n in self._running.values() if (n == REQUEST) is request]
        most = REQUESTS_AT_ONCE if request else OTHERS_AT_ONCE
        passes = all(pace.ready() for pace in paces) and len(alike) < most
        if passes:
            for pace in paces:
                pace.left -= 1
        return None if passes else "session.too_many"

    def _keep(self, id_: str, reply: Reply) -> Reply:
        kept = self._replies[id_] = {"type": "reply", "id": id_, **reply}
        if len(self._replies) > REPLIES_KEPT:
            del self._replies[next(iter(self._replies))]
        return kept

    async def _ask(self, id_: str, name: str, args: Mapping[str, object]) -> None:
        try:
            reply = _shown(await self._post(name, args, id_))
        except Exception as error:
            away = isinstance(error, OSError | ClientError)
            diagnostics.fault(error, name, expected=away)
            reply = _refused("session.app_away", self._rev(), {})
        del self._running[id_]
        await self._say(self._keep(id_, reply))
