import asyncio
import socket
from functools import partial

import pytest
from aiohttp import web

from ritmelli.kernel import Role
from ritmelli.kernel.keeper import Snapshot
from ritmelli.transports import http_local
from ritmelli.transports.events_test import EVENTS, phone, planted, volume
from ritmelli.transports.http_local_test import Client, served

STATES = 60
LONG = "x" * 100_000


def long_state(_: object, now: Snapshot, _role: Role, /) -> bytes:
    return f'event: state\ndata: {{"rev": {now.rev}, "long": "{LONG}"}}\n\n'.encode()


def sized(role: Role, sizes: list[int], asked: web.Request, /) -> Role:
    sizes.append(
        asked.get_extra_info("socket").getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    )
    return role


async def stalled(client: Client, /) -> socket.socket:
    loop, reader = asyncio.get_running_loop(), socket.socket()
    reader.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    reader.setblocking(False)
    await loop.sock_connect(reader, (client.host, client.port))
    asked = f"GET {EVENTS} HTTP/1.1\r\nHost: {client.host}:{client.port}\r\n\r\n"
    await loop.sock_sendall(reader, asked.encode())
    heard = b""
    while b'"rev": 0, "long"' not in heard:
        heard += await loop.sock_recv(reader, 64)
    return reader


def test_a_phone_that_stalls_then_hears_the_newest_state_and_few_old_ones(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    given, sizes = planted(request), list[int]()
    monkeypatch.setattr(http_local.Encoded, "state", long_state)

    async def talk(client: Client) -> int:
        with await stalled(client) as reader:
            for step in range(STATES):
                await volume(given[0], step / 100)
            heard = b""
            while f'"rev": {STATES},'.encode() not in heard:
                heard += await asyncio.get_running_loop().sock_recv(reader, 1 << 20)
        return heard.count(b'"rev": ')

    assert served(given, partial(sized, Role.PHONE, sizes), talk) <= 3
    assert sizes[-1] in (http_local.UNSENT, 2 * http_local.UNSENT)


def test_the_app_stops_with_a_phone_that_takes_nothing_and_is_then_lost(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(http_local.Encoded, "state", long_state)

    async def talk(client: Client) -> None:
        with await stalled(client):
            await client.app.shutdown()
            await client.server.close()

    served(planted(request), phone, talk)


def test_a_page_of_the_pc_that_is_behind_as_the_app_stops_hears_its_stream_to_the_end(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    given, sizes = planted(request), list[int]()
    monkeypatch.setattr(http_local.Encoded, "state", long_state)

    async def talk(client: Client) -> bytearray:
        with await stalled(client) as reader:
            for step in range(STATES):
                await volume(given[0], step / 100)
            await client.app.shutdown()
            closing = asyncio.create_task(client.server.close())
            heard = bytearray()
            while part := await asyncio.get_running_loop().sock_recv(reader, 1 << 20):
                heard += part
            await closing
        return heard

    heard = served(given, partial(sized, Role.PC, sizes), talk)
    assert heard.endswith(b"\n\n\r\n0\r\n\r\n")
    assert sizes[-1] >= sizes[0]
