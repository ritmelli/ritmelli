"""One session: it follows the app on this PC as the `remote` role, and only then links
to the relay, again after each drop."""

import asyncio
import json
from asyncio import FIRST_COMPLETED
from collections.abc import Callable, Coroutine, Mapping
from contextlib import suppress
from functools import partial
from typing import Any, NamedTuple
from weakref import WeakSet

from aiohttp import ClientSession, WSCloseCode

from ritmelli.ports.session.commands import Broken, Commands
from ritmelli.ports.session.cut import Cut
from ritmelli.ports.session.link import Link, Refused
from ritmelli.ports.session.local_app import LocalApp
from ritmelli.ports.session.pace import Pace
from ritmelli.ports.session.relink import Clock, Relink
from ritmelli.ports.session.states import States

BROKEN = 4400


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
        self._caps: dict[str, Any] = {"type": "caps"}
        self._new_caps = asyncio.Event()
        self._goodbye = ""

    async def run(self, left: asyncio.Queue[str]) -> str | None:
        """The reason the session ended: the one put in left, or the one of the link. An
        app that cannot be followed raises, as one that gives another role."""
        try:
            return await first(self._leave(left), self._linked(), self._app.follow())
        finally:
            await self._commands.close()
            await self._app.close()

    async def _leave(self, left: asyncio.Queue[str]) -> str:
        self._goodbye = await left.get()
        return self._goodbye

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
