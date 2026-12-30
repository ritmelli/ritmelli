import asyncio
import json
from collections.abc import Awaitable, Callable
from itertools import product
from secrets import token_hex
from typing import Any, override
from unittest.mock import patch

import pytest
from aiohttp.http import WebSocketWriter as Writer

from ritmelli.ports.session.audio_link_test import later
from ritmelli.ports.session.cut import TEXT_MESSAGE_BYTES
from ritmelli.ports.session.from_server import Refused, Welcome
from ritmelli.ports.session.link import HEARTBEAT_S, Link
from ritmelli.ports.session.outbound import Outbound
from ritmelli.ports.session.outbound_test import TLS
from ritmelli.ports.session.relay_test import FROM_PC, FROM_SERVER, SHARED, Held, Relay

type Dial = Callable[[], Link]
HELLO = FROM_PC["hello with an invite"]
CAPS = FROM_PC["caps"]
STOP = FROM_PC["the person pressed stop"]
WELCOME = FROM_SERVER["welcome"]


class ByHand(Relay):
    def __init__(self) -> None:
        super().__init__()
        self.taken = asyncio.Queue[Held]()

    @override
    async def follow(self, held: Held) -> None:
        self.taken.put_nowait(held)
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
    """The relay has the hello of a link, which waits for the welcome."""
    held = await relay.taken.get()
    await held[0].receive()
    await later(0)
    return held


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
        messages = link.messages()
        muted = await anext(messages)
        relay.open[0][1].abort()
        with pytest.raises(ConnectionError, match="dropped"):
            await anext(messages)
        second = await (link := dial()).open(invite=None, resume=first.resume)
        longest = text(int(TEXT_MESSAGE_BYTES))
        talk = [m for m in FROM_PC.values() if m["type"] not in ("hello", "end")]
        for each in (*talk, longest):
            await link.say(each)
        messages, [(socket, transport)] = link.messages(), relay.open
        assert await anext(messages) == muted
        await socket.send_json(WELCOME)
        for each in FROM_SERVER.values():
            if each["type"] not in ("welcome", "end"):
                await socket.send_json(each)
                assert await anext(messages) == each
        await socket.send_str(full := text(8192))
        transport.write(framed(1, full.encode()))
        assert [await anext(messages) for _ in "12"] == [json.loads(full)] * 2
        reading = asyncio.create_task(anext(messages))
        await link.end("host_ended")
        assert isinstance(reading.exception(), ConnectionError)
        again = FROM_PC["hello after a drop"] | {"resume": first.resume}
        talk = [HELLO, CAPS, again, *talk, json.loads(longest), STOP]
        assert (relay.messages, socket.close_code, socket.compress) == (talk, 1000, 15)
        assert [each.path_qs for each in relay.requests] == ["/session/v1/link"] * 2
        secrets = HELLO["invite"], first.resume, second.resume
        assert not [each for each in secrets if each in caplog.text]

    caplog.set_level("DEBUG")
    played(Relay, said)
    assert SHARED["limits"]["text_message_bytes"] == TEXT_MESSAGE_BYTES
    assert SHARED["limits"]["heartbeat_s"] == HEARTBEAT_S


def test_a_slow_relay_is_waited_for_and_a_silent_one_is_given_up() -> None:
    async def said(relay: ByHand, dial: Dial) -> None:
        opening = opened(link := dial())
        await asyncio.sleep(0)
        await later(9.5)
        socket, _ = await greeted(relay)
        await later(9.5)
        await socket.send_json(WELCOME)
        await opening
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


def test_a_stop_before_the_caps_only_closes_the_link() -> None:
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

    played(Relay, said)


def test_a_cancel_takes_along_neither_the_end_nor_what_others_say() -> None:
    async def said(relay: ByHand, dial: Dial) -> None:
        real = Writer.send_frame
        with patch.object(Writer, "send_frame", autospec=True) as sent:
            sent.side_effect = real
            opening = opened(link := dial())
            socket, _ = await greeted(relay)
        await socket.send_json(WELCOME)
        await opening
        wire: Any = sent.call_args_list[0].args[0].protocol
        wire.transport.set_write_buffer_limits(2**24)
        wire.pause_writing()
        reading = asyncio.create_task(anext(link.messages()))
        long = token_hex(500_000)
        gone, stays, last = [asyncio.create_task(link.say(long)) for _ in range(3)]
        assert [(await socket.receive()).data for _ in range(2)] == [long] * 2
        ending = asyncio.create_task(link.end("host_ended"))
        await asyncio.sleep(0)
        closing = asyncio.create_task(link.close(4400))
        gone.cancel()
        ending.cancel()
        await socket.send_json({"type": "later"})
        await asyncio.wait((gone, reading))
        assert isinstance(reading.exception(), ConnectionError) and not stays.done()
        with pytest.raises(ConnectionError):
            await link.say(CAPS)
        assert [(await socket.receive()).data for _ in "12"] == [long, json.dumps(STOP)]
        await lasts(ending, 0.6, 0.6, 0.6)
        assert (await socket.receive()).data == 1000
        await closing
        await asyncio.wait((stays, last))
        assert ending.cancelled() and not (stays.cancelled() or last.cancelled())

    played(ByHand, said)


def test_the_relay_ends_the_session_or_only_drops_the_link() -> None:
    async def said(relay: ByHand, dial: Dial) -> None:
        for mode, (last, reason, code) in product(("open", "read", "say"), ways):
            waiting: asyncio.Task[object] = opened(link := dial())
            socket, transport = await greeted(relay)
            if mode != "open":
                await socket.send_json(WELCOME)
                await waiting
            if mode == "read":
                waiting = asyncio.create_task(anext(link.messages()))
            transport.write(framed(9, b""))
            if isinstance(last, str):
                await socket.send_str(last)
            else:
                transport.write(last)
            if mode == "say":
                transport.write_eof()
            failed: object = None
            while failed is None:
                await asyncio.sleep(0)
                [failed] = await asyncio.gather(link.say(CAPS), return_exceptions=True)
            assert isinstance(failed, ConnectionError)
            if mode == "say":
                waiting = asyncio.create_task(anext(link.messages()))
            assert waiting.done() == (mode != "say")
            [error] = await asyncio.gather(waiting, return_exceptions=True)
            assert isinstance(error, Refused if reason else ConnectionError)
            assert getattr(error, "reason", None) == reason
            ending = asyncio.create_task(link.end("host_ended"))
            while mode != "say" and (heard := (await socket.receive()).data) != code:
                assert heard == json.dumps(CAPS)
            await ending

    ends = [each for each in FROM_SERVER.values() if each["type"] == "end"]
    closes = dict.fromkeys((1002, 1007, 1009, 4400), "refused")
    closes |= {4401: "expired", 4426: "outdated", 1000: None, 1001: None, 4429: None}
    ways: list[tuple[str | bytes, str | None, int]] = [
        *((json.dumps(each), each["reason"], 1000) for each in ends),
        ('{"type": "end", "reason": "later"}', "failed", 1000),
        *((each, "refused", 4400) for each in ("{", "[]", framed(2, b"{}"))),
        *((each, "refused", 1009) for each in (text(8193), framed(1, bytes(8193))[:4])),
        (framed(1, b"\xff"), "refused", 1007),
        (framed(3, b""), "refused", 1002),
        *((framed(8, code.to_bytes(2)), why, 1000) for code, why in closes.items()),
    ]
    played(ByHand, said)


def test_a_relay_that_does_not_take_the_link_hears_no_invite() -> None:
    async def said(relay: ByHand, _: Dial) -> None:
        loop, there = asyncio.get_running_loop(), relay.make_url("/").origin()
        relay.redirect = str(there)
        real = loop.create_connection
        with patch.object(loop, "create_connection", wraps=real) as made:
            async with Outbound(TLS).opened() as session:
                for address in (there, there / "other", there.with_scheme("https")):
                    with pytest.raises(ConnectionError, match="did not take"):
                        await opened(Link(str(address), HELLO["app"], session))
        assert made.call_args.kwargs["ssl"] is TLS and relay.taken.empty()

    played(ByHand, said)
