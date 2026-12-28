import asyncio
import ssl

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import RawTestServer

from ritmelli.ports.session.outbound import Outbound, Socket

TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def test_each_redirect_raises_and_the_address_it_names_is_never_asked() -> None:
    reached: list[str] = []

    async def elsewhere(request: web.BaseRequest) -> web.Response:
        reached.append(request.path)
        return web.Response()

    async def told(status: int) -> list[tuple[type, str]]:
        async def redirect(_: web.BaseRequest) -> web.Response:
            there = str(other.make_url("/there"))
            return web.Response(status=status, headers={"Location": there})

        async with (
            RawTestServer(elsewhere) as other,
            RawTestServer(redirect) as relay,
            Outbound(TLS).opened() as session,
        ):
            here = relay.make_url("/here")
            asked = session.get(here), session.ws_connect(here)
            ended = await asyncio.gather(*asked, return_exceptions=True)
            return [(type(each), str(each)) for each in ended]

    for status in (301, 302, 303, 307, 308):
        refused = aiohttp.ClientError, f"the relay answered {status}, a redirect"
        assert (asyncio.run(told(status)), reached) == ([refused, refused], [])


def test_with_no_redirect_a_get_and_a_websocket_go_through() -> None:
    async def answer(request: web.BaseRequest) -> web.StreamResponse:
        if request.path == "/get":
            return web.Response(text="got")
        socket = web.WebSocketResponse()
        await socket.prepare(request)
        await socket.send_str(await socket.receive_str())
        return socket

    async def talk() -> tuple[str, str]:
        async with RawTestServer(answer) as relay, Outbound(TLS).opened() as session:
            async with session.get(relay.make_url("/get")) as response:
                got = await response.text()
            async with session.ws_connect(relay.make_url("/socket")) as socket:
                assert isinstance(socket, Socket)
                async with asyncio.timeout(0.1):
                    assert await socket.queued_goodbye() is None
                await socket.send_str("said")
                return got, await socket.receive_str()

    assert asyncio.run(talk()) == ("got", "said")


def test_the_relay_is_greeted_with_the_tls_that_was_given() -> None:
    given = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    given.set_alpn_protocols(["the-given-tls"])
    greetings: list[bytes] = []

    async def hang_up(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        greetings.append(await reader.read(65536))
        writer.close()

    async def talk() -> None:
        relay = await asyncio.start_server(hang_up, "127.0.0.1", 0)
        port = relay.sockets[0].getsockname()[1]
        async with relay, Outbound(given).opened() as session:
            with pytest.raises(aiohttp.ClientConnectorError):
                await session.get(f"https://127.0.0.1:{port}/")

    asyncio.run(talk())
    [greeting] = greetings
    assert b"the-given-tls" in greeting
