import pytest

from ritmelli.ports.network.run import HomeAdapter
from ritmelli.transports.run_home_test import LOCAL, Network, url, went

VPN = "10.66.0.2"
WIFI = HomeAdapter("192.168.0.10", True, 35)
CABLE = HomeAdapter("192.168.0.11", True, 25)
WIFI_SITE = f"{WIFI.address}:8799"
CABLE_SITE = f"{CABLE.address}:8799"


def test_a_vpn_that_takes_the_route_gets_no_site_and_the_home_one_stays_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    routes = [WIFI.address, VPN, VPN, WIFI.address]
    adapters = [[WIFI], [WIFI], [WIFI._replace(gateway=False)], [WIFI]]
    network = went(monkeypatch, Network(routes, set(), set(), adapters=adapters))
    assert network.done == [f"opened {WIFI_SITE}"]
    assert network.posted == [url(WIFI.address)]
    assert network.hosts == [LOCAL | {WIFI_SITE}] * 4


def test_a_cable_opens_beside_the_wifi_which_closes_once_lost_and_opens_when_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    routes = [WIFI.address, *[CABLE.address] * 4]
    both = [WIFI, CABLE]
    adapters = [[WIFI], both, [CABLE], both, both]
    network = went(monkeypatch, Network(routes, set(), {5}, adapters=adapters))
    assert network.done == [
        f"opened {WIFI_SITE}",
        f"opened {CABLE_SITE}",
        f"closed {WIFI.address}",
        f"opened {WIFI_SITE}",
        f"closed {CABLE.address}",
        f"closed {WIFI.address}",
        f"opened {WIFI_SITE}",
        f"opened {CABLE_SITE}",
    ]
    assert network.posted == [url(WIFI.address), url(CABLE.address)]
    wifi, cable = LOCAL | {WIFI_SITE}, LOCAL | {CABLE_SITE}
    assert network.hosts == [wifi, wifi | cable, cable, wifi | cable, wifi | cable]


def test_an_address_on_no_home_adapter_closes_once_the_route_leaves_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    routes = [VPN, VPN, WIFI.address]
    network = went(
        monkeypatch, Network(routes, set(), set(), adapters=[[], [WIFI], [WIFI]])
    )
    assert network.done == [
        f"opened {VPN}:8799",
        f"closed {VPN}",
        f"opened {WIFI_SITE}",
    ]
    assert network.posted == [url(VPN), url(WIFI.address)]


def test_while_the_address_of_the_route_has_no_site_another_that_is_open_is_shown(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    routes = [WIFI.address, CABLE.address, CABLE.address, None]
    both = [WIFI, CABLE]
    adapters = [[WIFI], both, both, [WIFI._replace(gateway=False)]]
    network = went(monkeypatch, Network(routes, {2}, set(), adapters=adapters))
    shown = [url(WIFI.address), url(CABLE.address), url(WIFI.address)]
    assert network.posted == shown
    wifi = LOCAL | {WIFI_SITE}
    assert network.hosts == [wifi, wifi, wifi | {CABLE_SITE}, wifi]
    said = f"home network: no site on {CABLE_SITE}: no {CABLE.address}\n"
    assert capsys.readouterr().err == said
