"""One session: it links to the relay only after the app gives the `remote` role."""

import asyncio
import json
from collections.abc import Callable, Coroutine, Mapping
from contextlib import suppress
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
    def __init__(
        self, asked: Asked, out: ClientSession, say: Callable[[str], None], clock: Clock
    ) -> None:
        self._made = lambda: Link(asked.relay, asked.app, out)
        self._link, self._sends = self._made(), set[asyncio.Future[None]]()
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
        """What came before a failure is still read: an `end` in it is the reason. What
        still waits on the last link had the time between two links to fail alone."""
        for sent in self._sends:
            sent.cancel()
        link, code = self._made(), 1000
        try:
            with suppress(OSError):
                welcome = await link.open(invite=self._invite, resume=self._resume)
                self._resume = welcome.resume
                try:
                    works = self._ended(link, self._commands.take), self._tell(link, up)
                    return await first(*works)
                except OSError:
                    async with asyncio.timeout(0):
                        return await self._ended(link, lambda _: None)
        except Refused as refused:
            return refused.reason
        except Broken:
            code = 4400
            return "refused"
        finally:
            if self._goodbye:
                await link.end(self._goodbye)
            else:
                await link.close(code)

    async def _ended(self, link: Link, take: Callable[[Any], None]) -> str:
        """The reason in the `end` of the relay, after each command before it."""
        messages = link.messages()
        while (message := await anext(messages))["type"] != "end":
            if message["type"] == "command":
                take(message)
        return str(message["reason"])

    async def _tell(self, link: Link, up: Callable[[], None]) -> None:
        """The replies go to this link from here on, so none goes before its caps."""
        self._link = link
        await link.say(self._offered)
        self._states.again()
        up()
        await self._states.run()

    async def _show(self, snapshot: str) -> None:
        """The app gives its caps again when the child is back to it after a drop."""
        while not self._caps.empty():
            self._offered = self._caps.get_nowait()
            await self._link.say(self._offered)
        await self._say(snapshot)

    async def _reply(self, reply: Mapping[str, Any]) -> None:
        """One that does not go out before the drop is lost: the relay asks again."""
        with suppress(OSError):
            await self._say(reply)
            self._states.replied(reply["rev"])

    async def _say(self, message: Mapping[str, Any] | str) -> None:
        """Goes on when cancelled, or a long one that fails late is logged as unread."""
        sent = asyncio.ensure_future(self._link.say(message))
        self._sends.add(sent)
        sent.add_done_callback(self._sends.discard)
        sent.add_done_callback(lambda done: done.cancelled() or done.exception())
        await asyncio.shield(sent)
