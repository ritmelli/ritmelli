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
CUT_TEXT_LETTERS = Constant(
    1000,
    "letters",
    why="The app takes a title of any length, and one alone can fill a message.",
)
UNOPENED_BYTES = Constant(
    100_000,
    "bytes",
    why="A queue to cut is always longer: the names of its fields alone take more.",
)

type SayRaw = Callable[[str], Awaitable[None]]
type Sleep = Callable[[float], Awaitable[None]]


def _with_cut_texts(song: dict[str, object]) -> dict[str, object]:
    most = int(CUT_TEXT_LETTERS)
    return {k: v[:most] if isinstance(v, str) else v for k, v in song.items()}


def _cut(message: str) -> str:
    """Keeps the first QUEUE_ITEMS entries of the queue.

    If the message still reaches TEXT_MESSAGE_BYTES, each text of the track and of
    the entries keeps its first CUT_TEXT_LETTERS, and then as many entries as fit stay.
    json.dumps escapes what is not ASCII, so each letter it gives is one byte.
    """
    said = json.loads(message)
    queue = said["state"]["queue"]
    queue["items"] = queue["items"][: int(QUEUE_ITEMS)]
    shorter = json.dumps(said)
    if len(shorter) < TEXT_MESSAGE_BYTES:
        return shorter
    playback = said["state"]["playback"]
    playback["track"] = playback["track"] and _with_cut_texts(playback["track"])
    entries = [_with_cut_texts(entry) for entry in queue["items"]]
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
                message = self._message()
                self._next_at = self._now() + 1 / STATES_PER_SECOND
                await self._say(message)

    def _message(self) -> str:
        message = f'{{"type": "state", "rev": {self._rev}, {self._newest}'
        return _cut(message) if len(message) > UNOPENED_BYTES else message
