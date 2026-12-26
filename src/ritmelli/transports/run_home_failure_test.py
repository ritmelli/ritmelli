import asyncio
import socket

import pytest
from aiohttp import web

from ritmelli.transports import run
from ritmelli.transports.run_home_networks_test import (
    BARE_WIFI,
    CABLE,
    CABLE_SITE,
    ONE,
    TWO,
    VPN,
    WIFI,
    WIFI_SITE,
    ZEROTIER,
)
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


def test_with_no_site_on_the_route_another_is_shown_until_its_phone_is_disconnected(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    routes = [WIFI.address, *[CABLE.address] * 2, None, CABLE.address, None, VPN]
    routes += [ZEROTIER.address, WIFI.address]
    both, bare = [WIFI, CABLE], [CABLE._replace(gateway=None), BARE_WIFI]
    adapters = [[WIFI], both, both, [BARE_WIFI], both, bare, bare]
    adapters += [[*bare, ZEROTIER], [WIFI, ZEROTIER]]
    phones = [WIFI.address]
    network = went(
        monkeypatch, Network(routes, {2}, set(), OSError, adapters, phones, 7)
    )
    wifi, cable = url(WIFI.address), url(CABLE.address)
    others = [VPN, ZEROTIER.address]
    assert network.posted == [wifi, cable, wifi, cable, wifi, *map(url, others), wifi]
    vpn, zerotier = (LOCAL | {f"{each}:8799"} for each in others)
    held = [ONE, ONE, ONE | TWO, ONE, ONE | TWO, ONE]
    assert network.hosts == [*held, vpn, zerotier, ONE]
    said = f"home network: no site on {CABLE_SITE}: no {CABLE.address}\n"
    assert capsys.readouterr().err == said


def test_an_address_that_never_opens_holds_no_other_and_is_said_once(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    routes = [WIFI.address, *[CABLE.address] * 4]
    adapters = [[WIFI], *[[WIFI, CABLE]] * 4]
    phones = [WIFI.address]
    refused = {CABLE.address}
    network = went(
        monkeypatch, Network(routes, refused, {3}, OSError, adapters, phones)
    )
    opened = f"opened {WIFI_SITE}"
    assert network.done == [opened, f"closed {WIFI.address}", opened]
    assert network.hosts == [ONE] * 5
    assert network.posted == [url(WIFI.address)]
    said = f"home network: no site on {CABLE.address}:8799: no {CABLE.address}\n"
    assert (capsys.readouterr().err, caplog.records) == (said, [])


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
