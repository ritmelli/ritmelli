import asyncio
import json
import zlib
from collections.abc import Awaitable, Callable, Iterator
from itertools import product
from secrets import token_hex
from typing import Any, override
from unittest.mock import patch

import pytest
from aiohttp.http import WebSocketWriter as Writer

from ritmelli.diagnostics.calls_test import Told
from ritmelli.ports.session import relay_test
from ritmelli.ports.session.audio_link_test import frozen, later, write
from ritmelli.ports.session.cut import TEXT_MESSAGE_BYTES
from ritmelli.ports.session.from_server import CLOSED_AS, Welcome
from ritmelli.ports.session.from_server_test import LATER, LATER_END, WELCOME
from ritmelli.ports.session.link import HEARTBEAT_S, Link
from ritmelli.ports.session.outbound import Outbound
from ritmelli.ports.session.outbound_test import TLS
from ritmelli.ports.session.relay_test import CAPS, FROM_PC, HELLO, LIMITS, Held, Relay

type Dial = Callable[[], Link]


@pytest.fixture(autouse=True)
def nothing_told(
    capfd: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture, recorded: Told
) -> Iterator[None]:
    caplog.set_level("DEBUG")
    yield
    names = {each.name.split(".")[0] for each in caplog.get_records("call")}
    assert not any((*capfd.readouterr(), names - {"asyncio", "aiohttp"}, recorded))


class ByHand(Relay):
    def __init__(self) -> None:
        super().__init__()
        self.taken, self.first = asyncio.Queue[Held](), b""

    @override
    async def follow(self, held: Held) -> None:
        self.taken.put_nowait(held)
        if self.first:
            held[1].write(self.first)
            held[1].write_eof()
        await asyncio.Event().wait()


def played[R: Relay](kind: type[R], said: Callable[[R, Dial], Awaitable[None]]) -> None:
    async def served() -> None:
        async with (relay := kind()), Outbound(TLS).opened() as session:
            address = str(relay.make_url("/").origin())
            await said(relay, lambda: Link(address, HELLO["app"], session))

    asyncio.run(served())


def opened(link: Link) -> asyncio.Task[Welcome]:
    return asyncio.create_task(link.open(invite=HELLO["invite"], resume=None))


async def greeted(relay: ByHand) -> Held:
    """The relay has the hello of a link, or its drop, and the link had time to read."""
    held = await relay.taken.get()
    await held[0].receive()
    await later(0)
    return held


async def cut_off(ws: Writer, *sent: Any, **how: Any) -> None:
    while not ws.transport.is_closing():
        await asyncio.sleep(0)
    await write(ws, *sent, **how)


async def lasts(task: asyncio.Task[Any], *waits: float) -> None:
    for seconds in (0, *waits):
        assert not task.done()
        await later(seconds)
    assert task.done()


def text(size: int) -> str:
    return json.dumps({"type": "later", "x": "x" * (size - 26)})


def framed(opcode: int, data: bytes) -> bytes:
    size = b"\x7e" + len(data).to_bytes(2) if len(data) > 125 else bytes([len(data)])
    return bytes([0x80 | opcode]) + size + data


def test_a_session_talks_and_comes_back(caplog: pytest.LogCaptureFixture) -> None:
    async def said(relay: Relay, dial: Dial) -> None:
        first = await (link := dial()).open(invite=HELLO["invite"], resume=None)
        assert first == (WELCOME["session"], WELCOME["place"], [*relay.live][-1][1])
        await link.say(CAPS)
        muted = await anext(messages := link.messages())
        relay.open[0][1].abort()
        with pytest.raises(ConnectionError, match="dropped"):
            await anext(messages)
        second = await (link := dial()).open(invite=None, resume=first.resume)
        longest = json.loads(text(int(TEXT_MESSAGE_BYTES)))
        talk = [m for m in FROM_PC.values() if m["type"] not in ("hello", "end")]
        for each in (*talk, longest):
            await link.say(each)
        messages, [(socket, transport)] = link.messages(), relay.open
        assert await anext(messages) == muted
        await socket.send_json(WELCOME)
        for each in relay_test.FROM_SERVER.values():
            if each["type"] not in ("welcome", "end"):
                await socket.send_json(each)
                assert await anext(messages) == each
        await socket.send_str(full := text(8192))
        transport.write(framed(1, full.encode()))
        assert [await anext(messages) for _ in "12"] == [json.loads(full)] * 2
        await link.end("host_ended")
        again = relay_test.AGAIN | {"resume": first.resume}
        talk = [HELLO, CAPS, again, *talk, longest, FROM_PC["the person pressed stop"]]
        assert (relay.messages, socket.close_code, socket.compress) == (talk, 1000, 15)
        assert [each.path_qs for each in relay.requests] == [relay_test.LINK] * 2
        secrets = HELLO["invite"], first.resume, second.resume
        assert not [each for each in secrets if each in caplog.text]

    played(Relay, said)
    assert LIMITS["text_message_bytes"] == TEXT_MESSAGE_BYTES
    assert LIMITS["heartbeat_s"] == HEARTBEAT_S


def test_a_slow_relay_is_waited_for_and_a_silent_one_is_given_up() -> None:
    async def said(relay: ByHand, dial: Dial) -> None:
        first = opened(link := dial())
        await asyncio.sleep(0)
        await later(9.5)
        socket, _ = await greeted(relay)
        await later(9.5)
        await asyncio.gather(first, *map(socket.send_json, (LATER["message"], WELCOME)))
        reading = asyncio.create_task(anext(link.messages()))
        await lasts(reading, 9, 2, 4.5, 0.6)
        unwelcomed = opened(dial())
        await greeted(relay)
        await lasts(unwelcomed, 9.5, 1)
        late = opened(dial())
        await asyncio.sleep(0)
        await later(10.5)
        over = await asyncio.gather(reading, unwelcomed, late, return_exceptions=True)
        assert [*map(type, over)] == [ConnectionError, TimeoutError, TimeoutError]

    played(ByHand, said)


def test_a_close_says_no_end_and_neither_does_a_stop_before_the_caps() -> None:
    async def said(relay: Relay, dial: Dial) -> None:
        with pytest.raises(ConnectionError, match="is over"):
            await dial().say(CAPS)
        turns, up = 0, False
        while not up:
            opening = opened(link := dial())
            for _ in range(turns):
                await asyncio.sleep(0)
            up = opening.done()
            await link.end("host_ended")
            [got] = await asyncio.gather(opening, return_exceptions=True)
            assert isinstance(got, Welcome if up else ConnectionError)
            await link.close(1000)
            turns += 1
        await later(0)
        assert (relay.open, len(relay.requests)) == ([], turns)
        assert relay.messages in ([HELLO] * links for links in range(1, turns))
        await opened(link := dial())
        await link.say(CAPS)
        [(socket, _)] = relay.open
        await link.close(4400)
        assert (relay.messages[-1], socket.close_code) == (CAPS, 4400)

    played(Relay, said)


def test_a_cancel_takes_along_neither_the_end_nor_what_others_say() -> None:
    async def said(relay: ByHand, dial: Dial) -> None:
        with patch.object(Writer, "send_frame", autospec=True, wraps=write) as sent:
            opening = opened(link := dial())
            socket, _ = await greeted(relay)
        await socket.send_json(WELCOME)
        await opening
        wire: Any = sent.call_args_list[0].args[0].protocol
        wire.transport.set_write_buffer_limits(2**24)
        wire.pause_writing()
        reading = asyncio.create_task(anext(link.messages()))
        long = token_hex(300_000)
        gone, *stay = [asyncio.create_task(link.say(long)) for _ in "123"]
        with frozen():
            ending = asyncio.create_task(link.end("host_left"))
            assert (await socket.receive()).data == long
            closing = asyncio.create_task(link.close(4400))
            gone.cancel()
            ending.cancel()
            await socket.send_json(LATER["message"])
            await asyncio.wait((gone,))
            over = await asyncio.gather(reading, link.say(CAPS), return_exceptions=True)
            assert [*map(type, over)] == [ConnectionError] * 2
            heard = [(await socket.receive()).data for _ in "123"]
            assert heard == [long, long, json.dumps(FROM_PC["the app closed"])]
            await lasts(ending, 0.6, 0.6, 0.6)
            assert (await socket.receive()).data == 1000
            await asyncio.gather(closing, asyncio.gather(*stay, return_exceptions=True))
        assert [m for m in (gone, ending, *stay) if m.cancelled()] == [gone, ending]

    played(ByHand, said)


def test_the_relay_ends_the_session_or_only_drops_the_link() -> None:
    async def said(relay: ByHand, dial: Dial) -> None:
        for mode, (last, why, code) in product(("dial", "open", "read", "say"), ways):
            relay.first = framed(9, b"") + last if mode == "dial" else b""
            waiting: Awaitable[object] = opened(link := dial())
            with patch.object(Writer, "send_frame", cut_off if relay.first else write):
                socket, transport = await greeted(relay)
            if mode in ("read", "say"):
                await socket.send_json(WELCOME)
                await waiting
                waiting = anext(link.messages())
            if up := mode in ("open", "read"):
                waiting = asyncio.ensure_future(waiting)
            if mode != "dial":
                transport.write(framed(9, b"") + last)
            if mode == "say":
                transport.write_eof()
            with pytest.raises(ConnectionError):
                while True:
                    await asyncio.sleep(0)
                    await link.say(CAPS)
            assert not up or (asyncio.isfuture(waiting) and waiting.done())
            [error] = await asyncio.gather(waiting, return_exceptions=True)
            assert getattr(error, "reason", type(error)) == (why or ConnectionError)
            ending = asyncio.create_task(link.end("host_ended"))
            while up and (heard := (await socket.receive()).data) != code:
                assert heard == json.dumps(CAPS)
            await ending

    ends = [m for m in relay_test.FROM_SERVER.values() if m["type"] == "end"]
    closes = CLOSED_AS | dict.fromkeys((1000, 1001, 4429))
    ways: list[tuple[bytes, str | None, int]] = [
        *((framed(1, json.dumps(m).encode()), m["reason"], 1000) for m in ends),
        (framed(1, json.dumps(LATER_END["message"]).encode()), LATER_END["then"], 1000),
        *((framed(*m), "refused", 4400) for m in ((1, b"{"), (1, b"[]"), (2, b"{}"))),
        (framed(0x41, zlib.compress(text(8193).encode(), wbits=-15)), "refused", 1009),
        (framed(1, bytes(8193))[:4], "refused", 1009),
        (framed(1, b"\xff"), "refused", 1007),
        (framed(3, b""), "refused", 1002),
        *((framed(8, code.to_bytes(2)), why, 1000) for code, why in closes.items()),
    ]
    played(ByHand, said)


def test_a_link_no_relay_takes_is_a_drop_over_the_tls_it_was_given() -> None:
    async def said(relay: ByHand, _: Dial) -> None:
        relay.redirect = str(there := relay.make_url("/").origin())
        real = (loop := asyncio.get_running_loop()).create_connection
        with patch.object(loop, "create_connection", wraps=real) as made:
            async with Outbound(TLS).opened() as session:
                for address in (there, there / "other", there.with_scheme("https")):
                    with pytest.raises(ConnectionError, match="did not take"):
                        await opened(Link(str(address), HELLO["app"], session))
        assert made.call_args.kwargs["ssl"] is TLS

    played(ByHand, said)
