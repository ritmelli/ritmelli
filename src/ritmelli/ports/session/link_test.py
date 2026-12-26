import asyncio
import json
from collections.abc import Awaitable, Callable
from operator import methodcaller

import pytest
from aiohttp import ClientHandlerType, ClientRequest, ClientResponse, ClientSession, web
from aiohttp.test_utils import RawTestServer

from ritmelli.ports.session import cut, link
from ritmelli.ports.session.relay_test import FROM_PC, FROM_SERVER, LIMITS, LINK, Relay

type Frame = str | Callable[[asyncio.Transport], object]
type New = Callable[[str], link.Link]

WELCOME = json.dumps(FROM_SERVER["welcome"])
LATER = '{"type": "later"}'


class Scripted(RawTestServer):
    """Does these after the hello. A status but 101 is all it says, and 0 is silence."""

    def __init__(self, *frames: Frame, status: int = 101, packs: bool = True) -> None:
        super().__init__(self.served)
        self.frames, self.status, self.packs = frames, status, packs
        self.wires: list[asyncio.Transport] = []
        self.codes: list[int | None] = []

    async def served(self, request: web.BaseRequest) -> web.StreamResponse:
        await asyncio.sleep(0 if self.status else 60)
        wire = request.transport
        if self.status != 101 or request.path != LINK or not wire:
            return web.Response(status=self.status, headers={"Location": "/there"})
        socket = web.WebSocketResponse(compress=self.packs)
        await socket.prepare(request)
        await socket.receive()
        self.wires.append(wire)
        for frame in self.frames:
            await socket.send_str(frame) if isinstance(frame, str) else frame(wire)
        async for _ in socket:
            pass
        self.codes.append(socket.close_code)
        return socket

    async def close(self) -> None:
        for wire in self.wires:
            wire.abort()
        await super().close()


async def tls_kept(asked: ClientRequest, send: ClientHandlerType) -> ClientResponse:
    assert asked.ssl is True
    return await send(asked)


def use(relay: RawTestServer | Relay, used: Callable[[New], Awaitable[None]]) -> None:
    async def served() -> None:
        async with relay, ClientSession(middlewares=(tls_kept,)) as session:
            await used(lambda app: link.Link(str(relay.make_url("")), app, session))

    asyncio.run(served())


async def until(done: Callable[[], object], turns: int = 10**5) -> None:
    while not done() and (turns := turns - 1):
        await asyncio.sleep(0)


def test_what_the_pc_says_reaches_the_relay_as_the_file_has_it() -> None:
    invited, again, *said, stopped, left = FROM_PC.values()
    later = again | {"app": "1.10.0-beta", "resume": ""}
    whole = LATER.ljust(int(cut.TEXT_MESSAGE_BYTES))

    async def used(new: New) -> None:
        for hello, end in (invited, stopped), (again, left), (later, left):
            relay.live["resume", hello.get("resume")] = ""
            one = new(hello["app"])
            await one.open(invite=invited["invite"], resume=hello.get("resume"))
            socket = relay.open[-1][0]
            for each in (*said, *map(json.dumps, said), whole):
                await one.say(each)
            await one.end(end["reason"])
            assert (socket.compress, socket.close_code) == (15, 1000)
            assert relay.messages == [hello, *said, *said, json.loads(LATER), end]
            relay.messages.clear()

    use(relay := Relay(), used)
    ours = link.SECRET_CHARS, link.SERVER_MESSAGE_BYTES, link.HEARTBEAT_S
    names = "secret_chars", "server_message_bytes", "heartbeat_s", "text_message_bytes"
    assert [*ours, cut.TEXT_MESSAGE_BYTES] == [LIMITS[name] for name in names]


def test_each_wait_for_a_silent_relay_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    at = 0
    pause = methodcaller("pause_reading")

    async def after(due: int, waits: Awaitable[object]) -> None:
        nonlocal at
        start, task = at, asyncio.ensure_future(waits)
        while not task.done() and at < start + 60:
            for _ in range(20):
                await asyncio.sleep(0)
            at += not task.done()
        assert (at - start, isinstance(task.exception(), OSError)) == (due, due > 2)

    async def used(new: New) -> None:
        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: at)
        await after(10, new("1.2.0").open(invite="A", resume=None))
        relay.status, relay.frames = 101, (pause,)
        opens = asyncio.ensure_future(new("1.2.0").open(invite="A", resume=None))
        await until(lambda: relay.wires)
        await after(10, opens)
        relay.frames = (WELCOME, pause)
        for due in (15, 2):
            await (one := new("1.2.0")).open(invite="A", resume=None)
            waits = [asyncio.ensure_future(one.say("x" * 2**24)) for _ in range(3)]
            await asyncio.sleep(0)
            await one.say("x" * (2**18 - 44))
            waits[0].cancel()
            await after(due, one.end("idle") if due == 2 else anext(one.messages()))
            ended = await asyncio.gather(*waits, return_exceptions=True)
            assert [isinstance(each, OSError) for each in ended] == [False, True, True]

    use(relay := Scripted(status=0, packs=False), used)


def test_a_link_closes_from_outside_and_when_it_is_cancelled() -> None:
    async def used(new: New) -> None:
        one, two = new("1.2.0"), new("1.2.0")
        await one.close(4400)
        await one.end("host_left")
        opens = asyncio.ensure_future(one.open(invite="A", resume=None))
        await until(lambda: relay.wires)
        opens.cancel()
        await until(lambda: relay.codes)
        relay.frames = (WELCOME,)
        await two.open(invite="A", resume=None)
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(anext(two.messages()), 0.01)
        both = anext(two.messages()), two.close(4400)
        read, _ = await asyncio.gather(*both, return_exceptions=True)
        assert isinstance(read, OSError)
        await two.end("host_left")
        for down in (new("1.2.0"), two):
            with pytest.raises(OSError):
                await down.say(LATER)
        await until(lambda: len(relay.codes) == 2)

    use(relay := Scripted(), used)
    assert relay.codes == [1000, 4400]
