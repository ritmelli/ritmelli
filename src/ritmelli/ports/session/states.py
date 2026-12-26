import asyncio
import json
from collections.abc import Awaitable, Callable
from itertools import accumulate

from ritmelli.kernel import Constant

STATES_PER_SECOND = Constant(
    5,
    "snapshots",
    why="The app gives a snapshot for each rev, and a slider moved by hand gives many.",
)
QUEUE_ITEMS = Constant(
    1000,
    "entries",
    why="An entry past these plays days later, and each one weighs on every snapshot.",
)
TEXT_MESSAGE_BYTES = Constant(
    1_048_576,
    "bytes",
    why="The server can refuse a message that reaches this, which ends the session.",
)
UNOPENED_BYTES = Constant(
    100_000,
    "bytes",
    why="A queue to cut is always longer: the names of its fields alone take more.",
)

type SayRaw = Callable[[str], Awaitable[None]]
type Sleep = Callable[[float], Awaitable[None]]


def _cut(message: str) -> str:
    """Keeps the first QUEUE_ITEMS entries of the queue, or as many of them as fit.

    json.dumps escapes what is not ASCII, so each letter it gives is one byte.
    """
    said = json.loads(message)
    queue = said["state"]["queue"]
    entries = queue["items"][: int(QUEUE_ITEMS)]
    queue["items"] = []
    bare = len(json.dumps(said)) - len(", ")
    ends = accumulate(len(f", {json.dumps(entry)}") for entry in entries)
    fit = sum(bare + end < TEXT_MESSAGE_BYTES for end in ends)
    queue["items"] = entries[:fit]
    return json.dumps(said)


class States:
    """Picks the snapshots of the app that go out to the server.

    One equal to the last that went out is skipped, except after a reply or a caps.
    """

    def __init__(self, say: SayRaw, now: Callable[[], float], sleep: Sleep) -> None:
        self._say, self._now, self._sleep = say, now, sleep
        self._woken = asyncio.Event()
        self._rev = 0
        self._newest = ""
        self._sent = ""
        self._owed = set[int]()
        self._next_at = 0.0

    def heard(self, raw: str) -> None:
        start, _, self._newest = raw.partition(", ")
        self._rev = int(start.removeprefix('{"rev": '))
        self._woken.set()

    def rev(self) -> int:
        return self._rev

    def replied(self, rev: int) -> None:
        self._owed.add(rev)
        self._woken.set()

    def again(self) -> None:
        self._sent = ""
        self._woken.set()

    async def run(self) -> None:
        while True:
            await self._woken.wait()
            while (wait := self._next_at - self._now()) > 0:
                await self._sleep(wait)
            self._woken.clear()
            later = {rev for rev in self._owed if rev > self._rev}
            if self._newest and (self._newest != self._sent or later != self._owed):
                self._sent, self._owed = self._newest, later
                self._next_at = self._now() + 1 / STATES_PER_SECOND
                await self._say(self._message())

    def _message(self) -> str:
        message = f'{{"type": "state", "rev": {self._rev}, {self._newest}'
        return _cut(message) if len(message) > UNOPENED_BYTES else message
