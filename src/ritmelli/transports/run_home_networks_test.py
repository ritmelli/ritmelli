import pytest

from ritmelli.ports.network.run import HomeAdapter
from ritmelli.transports import run
from ritmelli.transports.run_home_test import LOCAL, Network, url, went

VPN = "10.66.0.2"
WIFI = HomeAdapter("192.168.0.10", 1, "192.168.0.1", True, 45, shared=False)
CABLE = HomeAdapter("192.168.0.11", 2, "192.168.0.1", True, 25, shared=False)
ZEROTIER = HomeAdapter("10.147.17.5", 3, None, False, 5, shared=False)
VIRTUAL = HomeAdapter("10.8.0.2", 4, "10.8.0.1", False, 5, shared=False)
GUEST = WIFI._replace(gateway="192.168.0.254")


def test_the_route_gives_way_only_to_a_real_card_with_a_gateway_and_only_to_a_vpn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bare = WIFI._replace(gateway=None)
    rounds: list[tuple[str | None, list[HomeAdapter], str | None]] = [
        (VPN, [ZEROTIER, VIRTUAL, WIFI, CABLE], CABLE.address),
        (VPN, [CABLE._replace(metric=55), WIFI], WIFI.address),
        (ZEROTIER.address, [ZEROTIER, WIFI], WIFI.address),
        (ZEROTIER.address, [ZEROTIER], ZEROTIER.address),
        (VIRTUAL.address, [VIRTUAL, WIFI], VIRTUAL.address),
        (bare.address, [bare, CABLE], bare.address),
        (VPN, [bare], VPN),
        (VPN, [WIFI._replace(shared=True)], VPN),
        (None, [ZEROTIER], None),
        (None, [CABLE, WIFI, VIRTUAL], None),
    ]
    for routed, adapters, address in rounds:
        monkeypatch.setattr(run, "routed_address", lambda now=routed: now)
        assert run.home_address(adapters, None) == address


def test_a_vpn_leaves_the_site_on_the_network_that_had_the_route_and_on_no_other_like_it(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    both, moved = [CABLE, WIFI], [CABLE, GUEST]
    wifi, cable, virtual = WIFI.address, CABLE.address, VIRTUAL.address
    looks: list[tuple[str | None, list[HomeAdapter], str | None]] = [
        (wifi, both, None),
        (VPN, both, cable),
        (wifi, both, wifi),
        (VPN, both, wifi),
        (virtual, [VIRTUAL, *both], virtual),
        (None, both, None),
        (VPN, both, wifi),
        (VPN, moved, cable),
        (VPN, both, cable),
        (wifi, both, wifi),
        (cable, both, None),
        (VPN, both, wifi),
        (VPN, [CABLE, WIFI._replace(adapter=5)], cable),
    ]
    routes, adapters, served = zip(*looks, strict=True)
    network = went(monkeypatch, Network(routes, {1, 11}, set(), adapters=adapters))
    shown = [cable, wifi, virtual, None, wifi, cable, wifi, None, wifi, cable]
    assert (network.posted, caplog.records) == ([url(each) for each in shown], [])
    assert network.hosts == [LOCAL | {f"{e}:8799"} if e else LOCAL for e in served]
