"""One session, in a process: it links to the relay only after the app gives the
`remote` role. In come the json that USAGE names, `voice on`, `voice off` and `stop`,
from the person, or the end, as the app closes. Out go `linked`, `lost`, `voice open`,
`voice <reason>` and, as the last, `ended <reason>`."""

import asyncio
import json
import os
import sys
from collections.abc import Callable, Coroutine, Iterable, Mapping, Sequence
from contextlib import suppress
from functools import partial
from io import StringIO
from itertools import chain
from random import random
from threading import Thread
from time import monotonic, sleep
from typing import Any, NamedTuple, NoReturn

from aiohttp import ClientSession

from ritmelli import diagnostics
from ritmelli.diagnostics import uncaught
from ritmelli.kernel import Constant
from ritmelli.ports.http.run import tls
from ritmelli.ports.process.stdout import say
from ritmelli.ports.session.audio_link import AudioLink
from ritmelli.ports.session.commands import Broken, Commands
from ritmelli.ports.session.cut import Cut
from ritmelli.ports.session.from_server import Refused
from ritmelli.ports.session.link import Link
from ritmelli.ports.session.local_app import LocalApp
from ritmelli.ports.session.outbound import Outbound
from ritmelli.ports.session.pace import Pace
from ritmelli.ports.session.relink import Clock, Relink
from ritmelli.ports.session.states import States
from ritmelli.ports.session.voice import Voice

FAILED = 1
CANNOT_RUN = 2
TURNS = {"voice on": True, "voice off": False}
USAGE = "--session reads the json of relay, app, port, remote, invite, voice and abi"
LEAVE_S = Constant(1.5, "s", why="A session has 2 s to leave, also when its app died.")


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
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        return next(task for task in tasks if task.done()).result()
    finally:
        for task in reversed(tasks):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


class Child:
    def __init__(
        self, asked: Asked, out: ClientSession, say: Callable[[str], None], clock: Clock
    ) -> None:
        self._made = lambda: Link(asked.relay, asked.app, out)
        self._link, self._next = self._made(), asyncio.Event()
        self._invite, self._resume = asked.invite, None
        self._app = LocalApp(asked.port, asked.remote, self._heard)
        self._states = States(self._show, Cut.shortened, clock.now, clock.sleep)
        rev, allows = self._states.rev, Pace(clock.now).allows
        self._commands = Commands(self._app.post, self._reply, rev, allows)
        self._relink = Relink(self._once, say, clock)
        self._voice = Voice(lambda: None, AudioLink(asked.relay, out).run, say, clock)
        self._caps, self._offered = asyncio.Queue[dict[str, Any]](), dict[str, Any]()
        self._goodbye = ""

    async def run(self, orders: asyncio.Queue[str]) -> str | None:
        """The orders are turns of the voice, and the last one is the reason to leave.
        Gives that, or the reason of the link, whose goodbye the voice does not delay.
        An app that cannot be followed raises, as one that gives another role."""
        try:
            works = self._leave(orders), self._voice.run(), self._linked()
            return await first(*works, self._app.follow())
        finally:
            await self._commands.close()
            await self._app.close()

    async def _leave(self, orders: asyncio.Queue[str]) -> str:
        while (order := await orders.get()) in TURNS:
            self._voice.turn(TURNS[order])
        self._voice.turn(False)
        self._goodbye = order
        return order

    def _heard(self, event: str, raw: str) -> None:
        if event == "state":
            self._states.heard(raw)
            return
        caps = {"type": "caps", **json.loads(raw)}
        self._commands.allow(caps["commands"])
        self._caps.put_nowait(caps)
        self._states.again()

    async def _linked(self) -> str:
        self._offered = await self._caps.get()
        return await self._relink.run()

    async def _once(self, up: Callable[[], None]) -> str | None:
        """What came before a failure is still read: an `end` in it is the reason. What
        still waits on the last link had 1 s or more between the two to fail alone."""
        self._next.set()
        self._next, link, code = asyncio.Event(), self._made(), 1000
        try:
            with suppress(OSError):
                welcome = await link.open(invite=self._invite, resume=self._resume)
                self._resume = welcome.resume
                self._voice.linked(welcome.resume)
                try:
                    return await first(self._ended(link, up=True), self._tell(link, up))
                except OSError:
                    async with asyncio.timeout(0):
                        return await self._ended(link, up=False)
        except Refused as refused:
            return refused.reason
        except Broken:
            code = 4400
            return "refused"
        finally:
            self._voice.dropped()
            await link.close(code)

    async def _ended(self, link: Link, *, up: bool) -> str:
        """The reason in the `end` of the relay. Replies go out between the commands."""
        messages = link.messages()
        while (message := await anext(messages))["type"] != "end":
            if up and message["type"] == "command":
                self._commands.take(message)
                await asyncio.sleep(0)
            elif message["type"] == "mic":
                self._voice.mic(bool(message["on"]))
        return str(message["reason"])

    async def _tell(self, link: Link, up: Callable[[], None]) -> None:
        """The replies go to this link from here on, so none goes before its caps. The
        goodbye goes while _ended still reads: only then does a close wait for the
        relay, and an exit drops what is on its way."""
        self._link = link
        try:
            await link.say(self._offered)
            self._states.again()
            up()
            await self._states.run()
        finally:
            if self._goodbye:
                await link.end(self._goodbye)

    async def _show(self, snapshot: str) -> None:
        """The app gives its caps again when the child is back to it after a drop. A
        long snapshot is still packed after its cancel: a failure there is read here."""
        while not self._caps.empty():
            self._offered = self._caps.get_nowait()
            await self._link.say(self._offered)
        await self._say(snapshot)

    async def _say(self, message: Mapping[str, Any] | str) -> None:
        """Goes on until the next link when its caller is cancelled."""
        sent = first(self._link.say(message), self._next.wait())
        done = asyncio.gather(sent, return_exceptions=True)
        if isinstance(failed := (await asyncio.shield(done))[0], Exception):
            raise failed

    async def _reply(self, reply: Mapping[str, Any]) -> None:
        """One that does not go out before the drop is lost: the relay asks again."""
        with suppress(OSError):
            await self._say(reply)
            self._states.replied(reply["rev"])


def end(reason: str | None) -> NoReturn:
    """At once: a thread that still looks up a name would hold a return from main."""
    try:
        say(f"ended {reason}")
    finally:
        os._exit(0)


def listen(lines: Iterable[str], give: Callable[[str], object]) -> None:
    """Gives each turn of the voice, and at the end the reason to leave."""
    reason = "host_left"
    for order in map(str.strip, lines):
        if order == "stop":
            reason = "host_ended"
            break
        if order in TURNS:
            give(order)
    give(reason)
    sleep(LEAVE_S)
    end(reason)


async def session(asked: Asked, lines: Iterable[str]) -> NoReturn:
    orders = asyncio.Queue[str]()
    give = partial(asyncio.get_running_loop().call_soon_threadsafe, orders.put_nowait)
    Thread(target=listen, args=(lines, give)).start()
    clock = Clock(monotonic, asyncio.sleep, random)
    try:
        async with Outbound(tls()).opened() as out:
            ended = await Child(asked, out, say, clock).run(orders)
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
    with uncaught.heard():
        return asyncio.run(session(asked, chain(["voice on"] * voice, lines)))
