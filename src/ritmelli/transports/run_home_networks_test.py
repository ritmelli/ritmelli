import pytest

from ritmelli.ports.network.run import HomeAdapter
from ritmelli.transports import run
from ritmelli.transports.run_home_test import LOCAL, Network, url, went

VPN = "10.66.0.2"
WIFI = HomeAdapter("192.168.0.10", gateway=True, metric=45)
CABLE = HomeAdapter("192.168.0.11", gateway=True, metric=25)
ZEROTIER = HomeAdapter("10.147.17.5", gateway=False, metric=5)
GUEST = HomeAdapter("192.168.0.1", gateway=True, metric=45)
BARE_WIFI = WIFI._replace(gateway=False)
BARE_CABLE = CABLE._replace(gateway=False)
WIFI_SITE = f"{WIFI.address}:8799"
CABLE_SITE = f"{CABLE.address}:8799"


def test_the_address_of_the_route_gives_way_to_one_whose_adapter_has_a_home_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rounds: list[tuple[str | None, list[HomeAdapter], str]] = [
        (WIFI.address, [CABLE, WIFI], WIFI.address),
        (VPN, [ZEROTIER, WIFI, CABLE], CABLE.address),
        (ZEROTIER.address, [ZEROTIER, WIFI], WIFI.address),
        (None, [CABLE, WIFI], CABLE.address),
        (ZEROTIER.address, [ZEROTIER], ZEROTIER.address),
        (VPN, [BARE_WIFI], VPN),
    ]
    routes, adapters, addresses = zip(*rounds, strict=True)
    network = Network(routes, set(), set(), adapters=adapters)
    monkeypatch.setattr(run, "routed_address", network.address)
    assert tuple(run.home_address(network.home_adapters()) for _ in rounds) == addresses


def test_a_vpn_that_takes_the_route_and_leaves_it_moves_neither_the_site_nor_the_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    routes = [WIFI.address, VPN, ZEROTIER.address, None, WIFI.address]
    adapters = [[WIFI], [WIFI], [ZEROTIER, WIFI], [WIFI], [WIFI]]
    network = went(monkeypatch, Network(routes, set(), set(), adapters=adapters))
    assert network.done == [f"opened {WIFI_SITE}"]
    assert network.posted == [url(WIFI.address)]
    assert network.hosts == [LOCAL | {WIFI_SITE}] * 5


def test_a_vpn_that_takes_the_gateway_off_the_wifi_too_gets_no_site_with_no_phone_yet(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    routes = [WIFI.address, VPN, ZEROTIER.address, WIFI.address, CABLE.address]
    adapters = [
        [WIFI],
        [BARE_WIFI],
        [BARE_WIFI, ZEROTIER],
        [WIFI, ZEROTIER],
        [BARE_WIFI, CABLE],
    ]
    network = went(monkeypatch, Network(routes, set(), set(), adapters=adapters))
    wifi, cable = f"opened {WIFI_SITE}", f"opened {CABLE_SITE}"
    assert network.done == [wifi, f"closed {WIFI.address}", cable]
    assert network.posted == [url(WIFI.address), url(CABLE.address)]


def test_a_cable_opens_beside_the_wifi_of_a_phone_which_closes_lost_and_opens_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    routes = [WIFI.address, *[CABLE.address] * 4]
    both = [WIFI, CABLE]
    adapters = [[WIFI], both, [CABLE], both, both]
    phones = [WIFI.address]
    network = went(monkeypatch, Network(routes, set(), {5}, OSError, adapters, phones))
    assert network.done[:6] == [
        f"opened {WIFI_SITE}",
        f"opened {CABLE_SITE}",
        f"closed {WIFI.address}",
        f"opened {WIFI_SITE}",
        f"closed {CABLE.address}",
        f"closed {WIFI.address}",
    ]
    assert sorted(network.done[6:]) == [f"opened {WIFI_SITE}", f"opened {CABLE_SITE}"]
    assert network.posted == [url(WIFI.address), url(CABLE.address)]
    wifi, cable = LOCAL | {WIFI_SITE}, LOCAL | {CABLE_SITE}
    assert network.hosts == [wifi, wifi | cable, cable, wifi | cable, wifi | cable]


def test_a_network_that_had_the_route_for_a_moment_closes_when_the_cable_is_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    passing = [(GUEST, GUEST.address), (ZEROTIER, ZEROTIER.address), (None, VPN)]
    routes, adapters, done = [CABLE.address], [[CABLE]], [f"opened {CABLE_SITE}"]
    for adapter, address in passing:
        now = [adapter] if adapter else []
        routes += [address, CABLE.address]
        adapters += [now, [*now, CABLE]]
        done += [f"closed {CABLE.address}", f"opened {address}:8799"]
        done += [f"closed {address}", f"opened {CABLE_SITE}"]
    phones = [CABLE.address, ZEROTIER.address, VPN]
    network = went(
        monkeypatch, Network(routes, set(), set(), OSError, adapters, phones)
    )
    assert network.done == done
    assert network.hosts[::2] == [LOCAL | {CABLE_SITE}] * 4


def test_with_no_site_on_the_route_another_is_shown_until_its_phone_is_disconnected(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    routes = [WIFI.address, *[CABLE.address] * 2, None, CABLE.address, None, VPN]
    both, bare = [WIFI, CABLE], [BARE_CABLE, BARE_WIFI]
    adapters = [[WIFI], both, both, [BARE_WIFI], both, bare, bare]
    phones = [WIFI.address]
    network = went(
        monkeypatch, Network(routes, {2}, set(), OSError, adapters, phones, 7)
    )
    wifi, cable = url(WIFI.address), url(CABLE.address)
    assert network.posted == [wifi, cable, wifi, cable, wifi, cable]
    one, two = LOCAL | {WIFI_SITE}, LOCAL | {WIFI_SITE, CABLE_SITE}
    assert network.hosts == [one, one, two, one, two, two, LOCAL | {CABLE_SITE}]
    said = f"home network: no site on {CABLE_SITE}: no {CABLE.address}\n"
    assert capsys.readouterr().err == said
