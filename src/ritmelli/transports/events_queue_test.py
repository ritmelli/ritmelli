import asyncio
import re
import socket
import time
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
REV = re.compile(rb'"rev": (\d+),')


def long_state(_: object, now: Snapshot, _role: Role, /) -> bytes:
    return f'event: state\ndata: {{"rev": {now.rev}, "long": "{LONG}"}}\n\n'.encode()


def sized(sizes: list[int], asked: web.Request, /) -> Role:
    sizes.append(
        asked.get_extra_info("socket").getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    )
    return Role.PHONE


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


def test_a_reader_that_stalls_then_hears_the_newest_state_and_few_old_ones(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    given, sizes = planted(request), list[int]()
    monkeypatch.setattr(http_local.Encoded, "state", long_state)

    async def talk(client: Client) -> list[int]:
        with await stalled(client) as reader:
            for step in range(STATES):
                await volume(given[0], step / 100)
            heard = b""
            while f'"rev": {STATES},'.encode() not in heard:
                heard += await asyncio.get_running_loop().sock_recv(reader, 1 << 20)
        return [int(each) for each in REV.findall(heard)]

    revs = served(given, partial(sized, sizes), talk)
    assert sizes[-1] in (16_384, 32_768)
    assert (revs == sorted(revs), revs[-1], len(revs) <= 3) == (True, STATES, True)


def test_the_app_stops_at_once_with_a_reader_that_takes_nothing(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(http_local.Encoded, "state", long_state)

    async def talk(client: Client) -> float:
        with await stalled(client):
            began = time.monotonic()
            await client.server.close()
            return time.monotonic() - began

    assert served(planted(request), phone, talk) < 1
    assert [record.getMessage() for record in caplog.records] == []


def test_the_app_stops_in_the_turn_that_loses_a_reader_that_takes_nothing(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = list[web.Request]()
    monkeypatch.setattr(http_local.Encoded, "state", long_state)

    def kept(each: web.Request, /) -> Role:
        asked.append(each)
        return Role.PHONE

    async def talk(client: Client) -> tuple[bool, bool]:
        with await stalled(client):
            transport = asked[0].transport
            assert transport is not None
            transport.abort()
            await asyncio.sleep(0)
            lost = asked[0].protocol.writing_paused, asked[0].transport is None
            await client.app.shutdown()
        return lost

    assert served(planted(request), kept, talk) == (True, True)
