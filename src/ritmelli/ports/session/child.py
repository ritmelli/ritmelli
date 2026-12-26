"""One session, in a process of its own: it follows the app on this PC as the `remote`
role, and only then links to the relay, again after each drop. The first line of its
input is the json that USAGE names. Then `voice on` and `voice off` are the person
turning the voice on and off, `stop` is the person ending the session, and the end of
the input is the app closing. Each fact is a line of its output: `linked`, `lost`,
`voice open`, `voice <reason>` and, as the last one, `ended <reason>`."""

import asyncio
import json
import os
import sys
from asyncio import FIRST_COMPLETED
from collections.abc import Callable, Coroutine, Iterable, Mapping, Sequence
from contextlib import suppress
from functools import partial
from io import StringIO
from itertools import chain
from random import random
from threading import Thread
from time import monotonic, sleep
from typing import Any, NamedTuple, NoReturn
from weakref import WeakSet

from aiohttp import ClientSession, WSCloseCode

from ritmelli import diagnostics
from ritmelli.kernel import Constant
from ritmelli.ports.http.run import tls
from ritmelli.ports.process.stdout import say
from ritmelli.ports.session.audio_link import AudioLink
from ritmelli.ports.session.commands import Broken, Commands
from ritmelli.ports.session.cut import Cut
from ritmelli.ports.session.link import Link, Refused
from ritmelli.ports.session.local_app import LocalApp
from ritmelli.ports.session.outbound import Outbound
from ritmelli.ports.session.pace import Pace
from ritmelli.ports.session.relink import Clock, Relink
from ritmelli.ports.session.states import States
from ritmelli.ports.session.voice import Voice

FAILED = 1
CANNOT_RUN = 2
BROKEN = 4400
TURNS = {"voice on": True, "voice off": False}
USAGE = "--session reads the json of relay, app, port, remote, invite, voice and abi"
LEAVE_S = Constant(
    1.5,
    "s",
    why="The app kills a child that takes 2 s to leave, but nobody kills one whose app"
    " died, and the goodbye to a relay that reads nothing takes longer than this.",
)


class Asked(NamedTuple):
    relay: str
    app: str
    port: int
    remote: str
    invite: str


async def first[T](*works: Coroutine[Any, Any, T]) -> T:
    """What the first of them to end gives or raises. The others are cancelled."""
    tasks = [asyncio.create_task(work) for work in works]
    try:
        await asyncio.wait(tasks, return_when=FIRST_COMPLETED)
        return next(task for task in tasks if task.done()).result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


class Child:
    """What outlives a dropped link: the secret that opens the next one, the commands
    with their replies, and the snapshots of the app."""

    def __init__(
        self, asked: Asked, out: ClientSession, say: Callable[[str], None], clock: Clock
    ) -> None:
        self._made = partial(Link, asked.relay, asked.app, out)
        self._link = self._made()
        self._secret = {"invite": asked.invite, "resume": None}
        self._app = LocalApp(asked.port, asked.remote, self._heard)
        self._states = States(self._show, Cut.shortened, clock.now, clock.sleep)
        rev, allows = self._states.rev, Pace(clock.now).allows
        self._commands = Commands(self._app.post, self._reply, rev, allows)
        self._replying = WeakSet[asyncio.Task[Any] | None]()
        self._relink = Relink(self._once, say, clock)
        audio = AudioLink(asked.relay, out)
        self._voice = Voice(lambda: None, audio.run, say, clock)
        self._caps: dict[str, Any] = {"type": "caps"}
        self._new_caps = asyncio.Event()
        self._goodbye = ""

    async def run(self, left: asyncio.Queue[str]) -> str | None:
        """The reason the session ended: the one put in left, or the one of the link. An
        app that cannot be followed raises, as one that gives another role."""
        try:
            works = self._leave(left), self._linked(), self._app.follow(), self._speak()
            return await first(*works)
        finally:
            await self._commands.close()
            await self._app.close()

    async def _leave(self, left: asyncio.Queue[str]) -> str:
        while (order := await left.get()) in TURNS:
            self._voice.turn(TURNS[order])
        self._goodbye = order
        return order

    async def _speak(self) -> None:
        """Only an error of the voice ends the session."""
        await self._voice.run()
        await asyncio.Event().wait()

    async def _linked(self) -> str:
        await self._new_caps.wait()
        return await self._relink.run()

    def _heard(self, event: str, raw: str) -> None:
        if event == "state":
            self._states.heard(raw)
            return
        self._caps |= json.loads(raw)
        self._commands.allow(self._caps["commands"])
        self._new_caps.set()
        self._states.again()

    async def _once(self, up: Callable[[], None]) -> str | None:
        link, code = self._made(), int(WSCloseCode.OK)
        try:
            welcome = await link.open(**self._secret)
            self._link = link
            self._secret = {"invite": None, "resume": welcome.resume}
            self._voice.linked(welcome.resume)
            await self._offer()
            self._states.again()
            up()
            ended = await self._talk()
        except Refused as refused:
            ended = refused.reason
        except Broken:
            ended, code = "refused", BROKEN
        except OSError:
            ended = None
        finally:
            self._voice.dropped()
            for task in filter(None, self._replying):
                task.cancel()
            await link.close(code)
        return ended

    async def _talk(self) -> str | None:
        try:
            return await first(self._listen(), self._states.run())
        finally:
            if self._goodbye:
                with suppress(OSError):
                    await self._link.end(self._goodbye)

    async def _listen(self) -> str | None:
        async for message in self._link.messages():
            match message:
                case {"type": "command"}:
                    self._commands.take(message)
                case {"type": "mic", "on": bool(on)}:
                    self._voice.mic(on)
                case {"type": "end", "reason": str(reason)}:
                    return reason
                case _:
                    pass
        return None

    async def _offer(self) -> None:
        self._new_caps.clear()
        await self._link.say(self._caps)

    async def _show(self, snapshot: str) -> None:
        """The app gives its caps again when the child is back to it after a drop."""
        if self._new_caps.is_set():
            await self._offer()
        await self._link.say(snapshot)

    async def _reply(self, reply: Mapping[str, Any]) -> None:
        """One that its link does not take is lost, and the wait for it ends with that
        link: on the next one the relay asks again."""
        self._replying.add(asyncio.current_task())
        with suppress(OSError):
            await self._link.say(reply)
            self._states.replied(reply["rev"])


def end(reason: str | None) -> NoReturn:
    """At once: a thread that still looks up a name would hold a return from main."""
    try:
        say(f"ended {reason}")
    finally:
        os._exit(0)


def listen(lines: Iterable[str], leave: Callable[[str], object]) -> None:
    """Gives each turn of the voice, and at the end the reason to leave."""
    reason = "host_left"
    for order in map(str.strip, lines):
        if order == "stop":
            reason = "host_ended"
            break
        if order in TURNS:
            leave(order)
    leave(reason)
    sleep(LEAVE_S)
    end(reason)


async def session(asked: Asked, lines: Iterable[str]) -> NoReturn:
    left = asyncio.Queue[str]()
    leave = partial(asyncio.get_running_loop().call_soon_threadsafe, left.put_nowait)
    Thread(target=listen, args=(lines, leave)).start()
    clock = Clock(monotonic, asyncio.sleep, random)
    try:
        async with Outbound(tls()).opened() as out:
            ended = await Child(asked, out, say, clock).run(left)
    except Exception as error:
        diagnostics.fault(error, "session")
        os._exit(FAILED)
    end(ended)


def main(args: Sequence[str]) -> int:
    """No microphone is there yet, so nothing reads `abi`."""
    lines = StringIO() if args or sys.stdin is None else sys.stdin
    given: Any = None
    with suppress(ValueError):
        given = json.loads(lines.readline())
    match given:
        case {
            "relay": str(relay),
            "app": str(app),
            "port": int(port),
            "remote": str(remote),
            "invite": str(invite),
            "voice": bool(voice),
            "abi": str(),
        }:
            asked = Asked(relay, app, port, remote, invite)
        case _:
            print(USAGE, file=sys.stderr)
            return CANNOT_RUN
    diagnostics.to_stderr()
    return asyncio.run(session(asked, chain(["voice on"] * voice, lines)))
