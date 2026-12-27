import asyncio
import socket

import pytest
from aiohttp import web

from ritmelli.transports import run
from ritmelli.transports.run_home_networks_test import BOTH, CABLE, VIRTUAL, WIFI
from ritmelli.transports.run_home_test import LOCAL, Network, url, went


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


def test_each_of_two_sites_opens_again_and_its_failures_are_said_once_until_it_opens(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    wifi, cable = WIFI.address, CABLE.address
    routes, adapters = [wifi, *[cable] * 6], [[WIFI], *[BOTH] * 6]
    given = Network(
        routes, {2, 3, 4, 6}, {3, 6}, adapters=adapters, visits=[wifi, *[None] * 6]
    )
    network = went(monkeypatch, given)
    shown = [wifi, None, cable, None, cable]
    assert network.posted == [url(each) for each in shown]
    one = LOCAL | {f"{wifi}:8799"}
    two = one | {f"{cable}:8799"}
    assert network.hosts == [one, one, LOCAL, LOCAL, two, LOCAL, two]
    at_wifi, at_cable = (
        f"home network: no site on {each}:8799: no {each}\n" for each in (wifi, cable)
    )
    assert capsys.readouterr().err == (at_cable + at_wifi) * 2


def test_a_failed_return_to_wifi_leaves_the_phone_on_the_cable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wifi, cable, virtual = WIFI.address, CABLE.address, VIRTUAL.address
    three = [*BOTH, VIRTUAL]
    given = Network(
        [wifi, cable, virtual, wifi, virtual],
        {4},
        set(),
        adapters=[[WIFI], BOTH, three, BOTH, three],
        visits=[wifi, cable, None, None, None],
    )
    network = went(monkeypatch, given)
    assert network.hosts[-1] == LOCAL | {f"{cable}:8799", f"{virtual}:8799"}


def test_a_site_that_fails_to_start_closes_its_socket_and_leaves_the_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    listening = socket.create_server(("127.0.0.1", 0))

    def bound(_address: tuple[str, int], /) -> socket.socket:
        return listening

    async def create_server(*_: object, **_named: object) -> None:
        raise Exception("no start")

    async def opened() -> None:
        runner = web.AppRunner(web.Application())
        await runner.setup()
        before = runner.sites
        monkeypatch.setattr(asyncio.get_running_loop(), "create_server", create_server)
        with pytest.raises(Exception, match="no start"):
            await run.home_site(runner, "127.0.0.1", 0)
        assert runner.sites == before

    monkeypatch.setattr(socket, "create_server", bound)
    asyncio.run(opened())
    assert listening.fileno() == -1
