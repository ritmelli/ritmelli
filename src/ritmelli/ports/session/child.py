"""One session: it links to the relay only after the app gives the `remote` role."""

import asyncio
import json
from collections.abc import Callable, Coroutine, Mapping
from contextlib import suppress
from typing import Any, NamedTuple

from aiohttp import ClientSession

from ritmelli.kernel import Constant
from ritmelli.ports.session.commands import REPLIES_WAITING, Broken, Commands
from ritmelli.ports.session.cut import Cut
from ritmelli.ports.session.from_server import Refused
from ritmelli.ports.session.link import Link
from ritmelli.ports.session.local_app import LocalApp
from ritmelli.ports.session.pace import Pace
from ritmelli.ports.session.relink import Clock
from ritmelli.ports.session.states import States

PACK_S = Constant(0.1, "s", why="aiohttp packs a snapshot of 1 MiB in 35 ms or less.")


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
        self._link = Link(asked.relay, asked.app, out)
        self._invite, self._say = asked.invite, say
        self._app = LocalApp(asked.port, asked.remote, self._heard)
        self._states = States(self._show, Cut.shortened, clock.now, clock.sleep)
        rev, allows = self._states.rev, Pace(clock.now).allows
        self._commands = Commands(self._app.post, self._reply, rev, allows)
        self._caps = asyncio.Queue[dict[str, Any]]()
        self._goodbye = ""

    async def run(self, left: asyncio.Queue[str]) -> str | None:
        """The reason put in left, or the one of the link, which has none after a drop.
        An app that cannot be followed raises, as one that gives another role."""
        try:
            return await first(self._leave(left), self._linked(), self._app.follow())
        finally:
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

    async def _linked(self) -> str | None:
        """What came before a failure is still read: an `end` in it is the reason."""
        caps, code = await self._caps.get(), 1000
        try:
            with suppress(OSError):
                await self._link.open(invite=self._invite, resume=None)
                try:
                    return await first(self._ended(up=True), self._tell(caps))
                except OSError:
                    async with asyncio.timeout(0):
                        return await self._ended(up=False)
        except Refused as refused:
            return refused.reason
        except Broken:
            code = 4400
            return "refused"
        finally:
            await self._commands.close()
            if self._goodbye:
                await self._link.end(self._goodbye)
            else:
                await self._link.close(code)

    async def _ended(self, *, up: bool) -> str:
        """The reason in the `end`. Its wait lets replies out from behind a snapshot."""
        messages = self._link.messages()
        while (message := await anext(messages))["type"] != "end":
            if up and message["type"] == "command":
                self._commands.take(message)
                await asyncio.sleep(PACK_S / REPLIES_WAITING)
        return str(message["reason"])

    async def _tell(self, caps: Mapping[str, object]) -> None:
        await self._link.say(caps)
        self._say("linked")
        await self._states.run()

    async def _show(self, snapshot: str) -> None:
        """The app gives its caps again when the child is back to it after a drop. A
        long snapshot is still packed after its cancel: a failure there is read here."""
        while not self._caps.empty():
            await self._link.say(self._caps.get_nowait())
        sent = asyncio.gather(self._link.say(snapshot), return_exceptions=True)
        if failed := (await asyncio.shield(sent))[0]:
            raise failed

    async def _reply(self, reply: Mapping[str, Any]) -> None:
        with suppress(OSError):
            await self._link.say(reply)
            self._states.replied(reply["rev"])
