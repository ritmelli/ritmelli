import asyncio

import pytest
from aiohttp import web
from aiohttp.test_utils import RawTestServer

from ritmelli.ports.session.child_test import Bench, asked_of, between, until
from ritmelli.ports.session.local_app import NotRemote
from ritmelli.ports.session.local_app_test import planted
from ritmelli.ports.session.relay_test import SHARED, Relay


def gives(events: str) -> RawTestServer:
    """An app whose stream is these events, once a link has had the time to open."""

    async def stream(_: web.BaseRequest) -> web.Response:
        for _turn in range(100):
            await asyncio.sleep(0)
        return web.Response(text=events)

    return RawTestServer(stream)


def test_what_the_relay_may_not_send_closes_with_4400_and_never_reaches_the_app(
    request: pytest.FixtureRequest,
) -> None:
    given = planted(request)
    broken = [each["text"] for each in SHARED["refused_from_server"]]

    async def said(bench: Bench) -> None:
        await bench.heard(3)
        socket, _ = bench.relay.open[-1]
        await socket.send_str(broken.pop())
        assert (await bench.ended, bench.said) == ("refused", ["linked"])
        await until(lambda: socket.closed)
        assert (socket.close_code, len(bench.relay.messages)) == (4400, 3)

    while broken:
        between(request, said, given)
    assert given[0].snapshot().rev == 0


def test_an_app_that_gives_another_role_opens_no_link() -> None:
    async def talk() -> None:
        pc = gives('event: caps\ndata: {"role": "pc"}\n\n')
        async with pc, (relay := Relay()):
            with pytest.raises(NotRemote):
                await Bench(asked_of(pc, relay), relay).ended
            assert relay.requests == []

    asyncio.run(talk())
