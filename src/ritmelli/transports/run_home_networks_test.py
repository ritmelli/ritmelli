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
BARE_WIFI = WIFI._replace(gateway=None)
WIFI_SITE = f"{WIFI.address}:8799"
CABLE_SITE = f"{CABLE.address}:8799"
ONE = LOCAL | {WIFI_SITE}
TWO = LOCAL | {CABLE_SITE}


def test_the_route_gives_way_only_to_a_real_card_with_a_gateway_and_only_to_a_vpn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rounds: list[tuple[str | None, list[HomeAdapter], str | None]] = [
        (VPN, [ZEROTIER, VIRTUAL, WIFI, CABLE], CABLE.address),
        (VPN, [CABLE._replace(metric=55), WIFI], WIFI.address),
        (ZEROTIER.address, [ZEROTIER, WIFI], WIFI.address),
        (ZEROTIER.address, [ZEROTIER], ZEROTIER.address),
        (VIRTUAL.address, [VIRTUAL, WIFI], VIRTUAL.address),
        (WIFI.address, [BARE_WIFI, CABLE], WIFI.address),
        (VPN, [BARE_WIFI], VPN),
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


def test_a_vpn_that_takes_the_gateway_off_the_wifi_of_a_phone_gets_no_site(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    routes = [WIFI.address, VPN, ZEROTIER.address, VIRTUAL.address, None, WIFI.address]
    others = [[], [ZEROTIER], [VIRTUAL], []]
    adapters = [[WIFI], *[[BARE_WIFI, *each] for each in others], [WIFI]]
    phones = [WIFI.address]
    network = went(
        monkeypatch, Network(routes, set(), set(), OSError, adapters, phones)
    )
    assert network.hosts == [ONE] * 6
    assert network.posted == [url(WIFI.address)]


def test_the_wifi_of_a_phone_stays_beside_the_cable_until_the_pc_leaves_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    both = [WIFI, CABLE]
    routes = [WIFI.address, WIFI.address, *[CABLE.address] * 6]
    adapters = [[WIFI], [WIFI], both, both, [BARE_WIFI, CABLE], both, [CABLE], both]
    phones = [WIFI.address, CABLE.address]
    network = went(monkeypatch, Network(routes, set(), {4}, OSError, adapters, phones))
    assert network.done[:2] == [f"opened {WIFI_SITE}", f"opened {CABLE_SITE}"]
    assert network.done[2:4] == [f"closed {WIFI.address}", f"closed {CABLE.address}"]
    assert sorted(network.done[4:6]) == sorted(network.done[:2])
    assert network.done[6:] == [f"closed {WIFI.address}"]
    assert network.hosts == [ONE, ONE, *[ONE | TWO] * 4, TWO, TWO]
    assert network.posted == [url(WIFI.address), url(CABLE.address)]


def test_another_network_that_gives_the_address_of_the_wifi_does_not_take_it_over(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    twin = VIRTUAL._replace(address=WIFI.address)
    taken = [[GUEST], [WIFI._replace(adapter=5)], [twin], [WIFI._replace(shared=True)]]
    both, phones = [CABLE, WIFI], [WIFI.address]
    for moved in ([CABLE, *each] for each in taken):
        for routed in (False, True):
            second = WIFI.address if routed else CABLE.address
            routes = [WIFI.address, second, CABLE.address, CABLE.address, None]
            adapters = [[WIFI], moved if routed else both, moved, both, moved]
            given = Network(routes, set(), set(), OSError, adapters, phones)
            beside = ONE if routed else ONE | TWO
            hosts = [ONE, beside, TWO, TWO, LOCAL]
            assert went(monkeypatch, given).hosts == hosts


def test_a_network_that_had_the_route_for_a_moment_closes_when_the_cable_is_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    far = WIFI._replace(address="10.20.30.40", gateway="10.20.30.1")
    near = WIFI._replace(address="192.168.0.1", gateway="192.168.0.254")
    bare = BARE_WIFI._replace(address="192.168.0.12")
    passing = [far, near, GUEST, bare, ZEROTIER, VIRTUAL, None]
    routes, adapters, done = [CABLE.address], [[CABLE]], [f"opened {CABLE_SITE}"]
    for adapter in passing:
        now, address = [adapter] if adapter else [], adapter.address if adapter else VPN
        routes += [address, CABLE.address, CABLE.address]
        adapters += [now, [*now, CABLE], [*now, CABLE]]
        done += [f"closed {CABLE.address}", f"opened {address}:8799"]
        done += [f"closed {address}", f"opened {CABLE_SITE}"]
    phones = [each.address for each in (CABLE, bare, ZEROTIER, VIRTUAL)]
    phones += [VPN]
    network = went(
        monkeypatch, Network(routes, set(), set(), OSError, adapters, phones)
    )
    assert network.done == done
    assert network.hosts[::3] == [*network.hosts[2::3], TWO] == [TWO] * 8
