import pytest

from ritmelli.ports.network.run import HomeAdapter
from ritmelli.transports import run
from ritmelli.transports.run_home_test import LOCAL, Network, url, went

VPN = "10.66.0.2"
WIFI = HomeAdapter("192.168.0.10", 1, "192.168.0.1", hardware=True, metric=45)
CABLE = HomeAdapter("192.168.0.11", 2, "192.168.0.1", hardware=True, metric=25)
ZEROTIER = HomeAdapter("10.147.17.5", 3, None, hardware=False, metric=5)
VIRTUAL = HomeAdapter("10.8.0.2", 4, "10.8.0.1", hardware=False, metric=5)
GUEST = WIFI._replace(gateway="192.168.0.254")


def test_the_route_gives_way_only_to_a_real_card_with_a_gateway_and_only_to_a_vpn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bare = WIFI._replace(gateway=None)
    slow = CABLE._replace(metric=55)
    twin = VIRTUAL._replace(address=WIFI.address)
    rounds: list[tuple[str | None, list[HomeAdapter], str | None]] = [
        (WIFI.address, [CABLE, WIFI], WIFI.address),
        (VPN, [ZEROTIER, VIRTUAL, WIFI, CABLE], CABLE.address),
        (VPN, [slow, WIFI], WIFI.address),
        (ZEROTIER.address, [ZEROTIER, WIFI], WIFI.address),
        (ZEROTIER.address, [ZEROTIER], ZEROTIER.address),
        (VIRTUAL.address, [VIRTUAL, WIFI], VIRTUAL.address),
        (bare.address, [bare, CABLE], bare.address),
        (VPN, [bare], VPN),
        (VPN, [VIRTUAL], VPN),
        (VPN, [WIFI, twin], VPN),
        (None, [ZEROTIER], None),
        (None, [CABLE, WIFI, VIRTUAL], None),
    ]
    for routed, adapters, address in rounds:
        monkeypatch.setattr(run, "routed_address", lambda now=routed: now)
        assert run.home_address(adapters, None) == address


def test_a_vpn_leaves_the_site_on_the_network_that_had_the_route_and_on_no_other_like_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    both, moved = [CABLE, WIFI], [CABLE, GUEST]
    lone = WIFI._replace(adapter=5)
    routes = [WIFI.address, VPN, ZEROTIER.address, None, VPN, VPN, VPN, WIFI.address]
    adapters = [both, both, [ZEROTIER, *both], both, both, moved, both, both]
    routes, adapters = [*routes, VPN, None], [*adapters, [CABLE, lone], both]
    network = went(monkeypatch, Network(routes, set(), set(), adapters=adapters))
    wifi, cable, none = url(WIFI.address), url(CABLE.address), url(None)
    assert network.posted == [wifi, none, wifi, cable, wifi, cable, none]
    one, two = LOCAL | {f"{WIFI.address}:8799"}, LOCAL | {f"{CABLE.address}:8799"}
    assert network.hosts == [one, one, one, LOCAL, one, two, two, one, two, LOCAL]
