import asyncio
import socket

import pytest
from aiohttp import web

from ritmelli.transports import run
from ritmelli.transports.run_home_test import Network, url, went


def test_an_error_leaves_one_stack_until_a_try_works_and_no_address_while_no_site_is_open(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    broken = Network(["a", "a", "a", "b", "b"], {1, 2, 4}, set(), Exception)
    network = went(monkeypatch, broken)
    assert network.done == ["opened a:8799", "closed a", "opened b:8799"]
    assert network.posted == [url("a"), url(None), url("b")]
    assert network.waited == [run.HOME_EVERY] * 5
    errors = [
        (each.name, each.exc_info and str(each.exc_info[1])) for each in caplog.records
    ]
    assert errors == [("home", "no a"), ("home", "no b")]


def test_a_site_that_fails_to_start_closes_its_socket_so_the_next_try_can_bind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    listening = socket.create_server(("127.0.0.1", 0))

    def bound(_address: tuple[str, int], /) -> socket.socket:
        return listening

    async def start(_site: web.SockSite, /) -> None:
        raise Exception("no start")

    async def opened() -> None:
        runner = web.AppRunner(web.Application())
        await runner.setup()
        await run.home_site(runner, "127.0.0.1", 0)

    monkeypatch.setattr(socket, "create_server", bound)
    monkeypatch.setattr(web.SockSite, "start", start)
    with pytest.raises(Exception, match="no start"):
        asyncio.run(opened())
    assert listening.fileno() == -1
