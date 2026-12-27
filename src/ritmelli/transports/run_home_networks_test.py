import pytest

from ritmelli.ports.network.run import HomeAdapter
from ritmelli.transports import run
from ritmelli.transports.run_home_test import DISCONNECT, LOCAL, Network, url, went

VPN = "10.66.0.2"
WIFI = HomeAdapter("192.168.0.10", 1, "192.168.0.1", True, 45, shared=False)
CABLE = HomeAdapter("192.168.0.11", 2, "192.168.0.1", True, 25, shared=False)
ZEROTIER = HomeAdapter("10.147.17.5", 3, None, False, 5, shared=False)
VIRTUAL = HomeAdapter("10.8.0.2", 4, "10.8.0.1", False, 5, shared=False)
GUEST = WIFI._replace(gateway="192.168.0.254")
BOTH = [WIFI, CABLE]

type Look = tuple[str | None, list[HomeAdapter], str | None, list[str]]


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


def looked(monkeypatch: pytest.MonkeyPatch, looks: list[Look]) -> Network:
    """Each look gives the route, adapters, a visit, disconnect or no action, and the
    addresses served. The displayed address comes first when there is one."""
    routes, adapters, visits, served = zip(*looks, strict=True)
    given = Network(routes, set(), set(), adapters=adapters, visits=visits)
    network = went(monkeypatch, given)
    assert network.hosts == [LOCAL | {f"{at}:8799" for at in each} for each in served]
    return network


def test_the_last_network_a_phone_came_by_stays_beside_the_address_that_is_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wifi, cable, virtual = WIFI.address, CABLE.address, VIRTUAL.address
    bare = WIFI._replace(gateway=None)
    looks: list[Look] = [
        (wifi, [bare], wifi, [wifi]),
        (cable, [bare, CABLE], None, [cable]),
        (wifi, [WIFI], wifi, [wifi]),
        (cable, BOTH, None, [cable, wifi]),
        (virtual, [*BOTH, VIRTUAL], None, [virtual, wifi]),
        (None, BOTH, None, [wifi]),
        (VPN, BOTH, None, [cable, wifi]),
        (wifi, BOTH, None, [wifi]),
        (cable, BOTH, cable, [cable, wifi]),
        (virtual, [*BOTH, VIRTUAL], virtual, [virtual, cable]),
        (wifi, BOTH, None, [wifi, cable]),
        (wifi, BOTH, None, [wifi, cable]),
        (cable, BOTH, None, [cable, wifi]),
        (cable, [CABLE], None, [cable]),
        (cable, BOTH, None, [cable]),
    ]
    network = looked(monkeypatch, looks)
    ways = [wifi, cable, virtual]
    shown = [wifi, cable, *ways, None, cable, *ways, wifi, cable]
    assert network.posted == [url(each) for each in shown]
    opened = [f"opened {each}:8799" for each in ways]
    assert [network.done.count(each) for each in opened] == [3, 4, 2]


def test_the_network_of_a_phone_closes_at_the_first_look_that_does_not_find_it_the_same(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wifi, cable = WIFI.address, CABLE.address
    for moved in (
        GUEST,
        WIFI._replace(adapter=5),
        WIFI._replace(gateway=None),
        WIFI._replace(hardware=False),
        WIFI._replace(shared=True),
    ):
        looks: list[Look] = [
            (wifi, [WIFI], wifi, [wifi]),
            (cable, BOTH, None, [cable, wifi]),
            (cable, [CABLE, moved], None, [cable]),
            (cable, BOTH, None, [cable]),
            (wifi, BOTH, wifi, [wifi]),
            (wifi, [moved], None, [wifi]),
            (wifi, BOTH, None, [wifi]),
            (cable, BOTH, None, [cable]),
        ]
        looked(monkeypatch, looks)


def test_after_disconnect_a_vpn_leaves_the_site_on_the_cable_and_not_on_the_wifi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wifi, cable, virtual = WIFI.address, CABLE.address, VIRTUAL.address
    for address in (wifi, "10.20.30.40"):
        after = [WIFI._replace(address=address, metric=15), CABLE, VIRTUAL]
        looks: list[Look] = [
            (wifi, [WIFI], wifi, [wifi]),
            (cable, BOTH, None, [cable, wifi]),
            (virtual, [*BOTH, VIRTUAL], DISCONNECT, [virtual, wifi]),
            (virtual, after, None, [virtual]),
            (VPN, after, None, [cable]),
        ]
        network = looked(monkeypatch, looks)
        assert network.posted == [url(each) for each in (wifi, cable, virtual, cable)]
