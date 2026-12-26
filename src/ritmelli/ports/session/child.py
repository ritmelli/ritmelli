"""One session: it links to the relay only after the app gives the `remote` role."""

import asyncio
import json
from collections.abc import Callable, Coroutine, Mapping
from contextlib import suppress
from functools import partial
from typing import Any, NamedTuple

from aiohttp import ClientSession

from ritmelli.ports.session.commands import Broken, Commands
from ritmelli.ports.session.cut import Cut
from ritmelli.ports.session.from_server import Refused
from ritmelli.ports.session.link import Link
from ritmelli.ports.session.local_app import LocalApp
from ritmelli.ports.session.pace import Pace
from ritmelli.ports.session.relink import Clock, Relink
from ritmelli.ports.session.states import States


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
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


class Child:
    """The resume, the caps, the commands and the snapshots outlive a dropped link."""

    def __init__(
        self, asked: Asked, out: ClientSession, say: Callable[[str], None], clock: Clock
    ) -> None:
        self._made = partial(Link, asked.relay, asked.app, out)
        self._link, self._dropped = self._made(), asyncio.Event()
        self._invite, self._resume = asked.invite, None
        self._app = LocalApp(asked.port, asked.remote, self._heard)
        self._states = States(self._show, Cut.shortened, clock.now, clock.sleep)
        rev, allows = self._states.rev, Pace(clock.now).allows
        self._commands = Commands(self._app.post, self._reply, rev, allows)
        self._relink = Relink(self._once, say, clock)
        self._caps, self._offered = asyncio.Queue[dict[str, Any]](), dict[str, Any]()
        self._goodbye = ""

    async def run(self, left: asyncio.Queue[str]) -> str | None:
        """The reason put in left, or the one of the link, which is back after a drop.
        An app that cannot be followed raises, as one that gives another role."""
        try:
            return await first(self._leave(left), self._linked(), self._app.follow())
        finally:
            await self._commands.close()
            await self._app.close()

    async def _leave(self, left: asyncio.Queue[str]) -> str:
        self._goodbye = await left.get()
        return self._goodbye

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
        """What came before a failure is still read: an `end` in it is the reason."""
        link, code = self._made(), 1000
        try:
            with suppress(OSError):
                welcome = await link.open(invite=self._invite, resume=self._resume)
                self._resume = welcome.resume
                try:
                    works = self._ended(link, up=True), self._tell(link, up)
                    return await first(*works)
                except OSError:
                    async with asyncio.timeout(0):
                        return await self._ended(link, up=False)
        except Refused as refused:
            return refused.reason
        except Broken:
            code = 4400
            return "refused"
        finally:
            if self._goodbye:
                await self._commands.close()
                await link.end(self._goodbye)
            else:
                await link.close(code)
                self._dropped.set()

    async def _ended(self, link: Link, *, up: bool) -> str:
        """The reason in the `end` of the relay. Replies go out between the commands."""
        messages = link.messages()
        while (message := await anext(messages))["type"] != "end":
            if up and message["type"] == "command":
                self._commands.take(message)
                await asyncio.sleep(0)
        return str(message["reason"])

    async def _tell(self, link: Link, up: Callable[[], None]) -> None:
        """The replies go to this link only from here on: one before its caps would
        break the protocol."""
        self._link, self._dropped = link, asyncio.Event()
        await link.say(self._offered)
        self._states.again()
        up()
        await self._states.run()

    async def _show(self, snapshot: str) -> None:
        """The app gives its caps again when the child is back to it after a drop. A
        long snapshot is still packed after its cancel: a failure there is read here."""
        while not self._caps.empty():
            self._offered = self._caps.get_nowait()
            await self._link.say(self._offered)
        sent = asyncio.gather(self._link.say(snapshot), return_exceptions=True)
        if failed := (await asyncio.shield(sent))[0]:
            raise failed

    async def _reply(self, reply: Mapping[str, Any]) -> None:
        """One that does not go out before the drop is lost: the relay asks again."""
        with suppress(OSError):
            if not await first(self._link.say(reply), self._dropped.wait()):
                self._states.replied(reply["rev"])
