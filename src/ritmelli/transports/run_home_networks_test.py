import pytest

from ritmelli.ports.network.run import HomeAdapter
from ritmelli.transports import run
from ritmelli.transports.run_home_test import LOCAL, Network, url, went

VPN = "10.66.0.2"
WIFI = HomeAdapter("192.168.0.10", gateway=True, metric=45)
CABLE = HomeAdapter("192.168.0.11", gateway=True, metric=25)
ZEROTIER = HomeAdapter("10.147.17.5", gateway=False, metric=5)


def test_the_address_of_the_route_gives_way_to_one_whose_adapter_has_a_home_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rounds: list[tuple[str | None, list[HomeAdapter], str]] = [
        (WIFI.address, [CABLE, WIFI], WIFI.address),
        (VPN, [ZEROTIER, WIFI, CABLE], CABLE.address),
        (ZEROTIER.address, [ZEROTIER, WIFI], WIFI.address),
        (None, [CABLE, WIFI], CABLE.address),
        (ZEROTIER.address, [ZEROTIER], ZEROTIER.address),
        (VPN, [WIFI._replace(gateway=False)], VPN),
    ]
    routes, adapters, addresses = zip(*rounds, strict=True)
    network = Network(routes, set(), set(), adapters=adapters)
    monkeypatch.setattr(run, "routed_address", network.address)
    monkeypatch.setattr(run, "home_adapters", network.home_adapters)
    assert tuple(run.home_address() for _ in rounds) == addresses


def test_a_vpn_that_takes_the_route_and_leaves_it_moves_neither_the_site_nor_the_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    routes = [WIFI.address, VPN, ZEROTIER.address, None, WIFI.address]
    adapters = [[WIFI], [WIFI], [ZEROTIER, WIFI], [WIFI], [WIFI]]
    network = went(monkeypatch, Network(routes, set(), set(), adapters=adapters))
    assert network.done == [f"opened {WIFI.address}:8799"]
    assert network.posted == [url(WIFI.address)]
    assert network.hosts == [LOCAL | {f"{WIFI.address}:8799"}] * 5
