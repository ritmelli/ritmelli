import ctypes
import os
import socket
import sys
from itertools import pairwise
from typing import Any

import pytest

from ritmelli.ports.network.run import Adapter, Address, HomeAdapter, home_adapters

ETHERNET = 6
WIFI = 71
VPN = 53
PPP = 23
MOBILE = 243
UP = 1
DOWN = 2
LOWER_LAYER_DOWN = 7
OVERFLOW = 111
ERROR_NO_DATA = 232
ROUTER = ["192.168.0.1"]
ZEROTIER = ["25.255.255.254"]
runner = pytest.mark.skipif(
    os.environ.get("GITHUB_ACTIONS") != "true" or sys.platform != "win32",
    reason="a machine whose one route leaves by Ethernet",
)


class Windows:
    """GetAdaptersAddresses over adapters of (type, status, gateways, addresses), whose
    table grows once between two calls."""

    def __init__(self, *given: tuple[int, int, list[str], list[str]]) -> None:
        self.error = 0
        self.asked: list[tuple[int, int, int]] = []
        self.needed = [8, ctypes.sizeof(Adapter)]
        self.kept: list[object] = []
        self.adapters = [
            Adapter(
                type=kind,
                status=status,
                gateway=self.listed(gateways),
                unicast=self.listed(addresses),
                ipv4_metric=metric,
            )
            for metric, (kind, status, gateways, addresses) in enumerate(given)
        ]
        self.link(self.adapters)

    def listed(self, addresses: list[str]) -> int | None:
        inet = [bytes(4) + socket.inet_aton(each) for each in addresses]
        sockaddrs = [ctypes.create_string_buffer(each) for each in inet]
        made = [Address(sockaddr=ctypes.addressof(each)) for each in sockaddrs]
        self.kept += [sockaddrs, made]
        return self.link(made)

    def link(self, made: list[Any]) -> int | None:
        for each, after in pairwise(made):
            each.next = ctypes.addressof(after)
        return ctypes.addressof(made[0]) if made else None

    def GetAdaptersAddresses(self, *asked: Any) -> int:
        family, flags, reserved, table, size = asked
        self.asked.append((family, flags, len(table)))
        given = ctypes.cast(size, ctypes.POINTER(ctypes.c_uint32)).contents
        assert (reserved, given.value) == (None, len(table))
        if self.needed:
            given.value = self.needed.pop(0)
            return OVERFLOW
        ctypes.memmove(table, ctypes.addressof(self.adapters[0]), len(table))
        return self.error


def test_only_the_home_addresses_of_ethernet_and_wifi_adapters_that_are_up_are_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows = Windows(
        (VPN, UP, ROUTER, ["10.66.0.2"]),
        (ETHERNET, UP, ROUTER, ["26.1.2.3", "192.168.0.10", "169.254.7.7"]),
        (WIFI, UP, [], ["10.0.0.9", "172.16.0.1", "172.32.0.1"]),
        (WIFI, DOWN, ROUTER, ["192.168.0.12"]),
        (ETHERNET, LOWER_LAYER_DOWN, ROUTER, ["192.168.0.13"]),
        (PPP, UP, ROUTER, ["10.0.0.7"]),
        (MOBILE, UP, ROUTER, ["10.0.0.6"]),
        (ETHERNET, UP, ROUTER, ["100.64.0.5", "172.31.255.254"]),
        (ETHERNET, UP, ZEROTIER, ["10.255.255.254", "9.255.255.254", "11.0.0.1"]),
        (WIFI, UP, [*ZEROTIER, *ROUTER], ["192.168.255.254", "192.169.0.1"]),
        (WIFI, UP, ["0.0.0.0"], ["172.15.255.254", "192.167.255.254", "10.0.0.8"]),
    )
    monkeypatch.setattr(ctypes, "WinDLL", {"iphlpapi": windows}.get, raising=False)
    assert home_adapters() == [
        HomeAdapter("192.168.0.10", gateway=True, metric=1),
        HomeAdapter("10.0.0.9", gateway=False, metric=2),
        HomeAdapter("172.16.0.1", gateway=False, metric=2),
        HomeAdapter("172.31.255.254", gateway=True, metric=7),
        HomeAdapter("10.255.255.254", gateway=False, metric=8),
        HomeAdapter("192.168.255.254", gateway=True, metric=9),
        HomeAdapter("10.0.0.8", gateway=False, metric=10),
    ]
    sizes = [0, 8, ctypes.sizeof(Adapter)]
    assert windows.asked == [(2, 0x80, size) for size in sizes]


def test_no_adapter_is_listed_when_windows_answers_with_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows = Windows((ETHERNET, UP, ROUTER, ["192.168.0.10"]))
    windows.error = ERROR_NO_DATA
    monkeypatch.setattr(ctypes, "WinDLL", {"iphlpapi": windows}.get, raising=False)
    assert home_adapters() == []


def test_each_field_read_sits_where_the_iphlpapi_header_of_windows_puts_it() -> None:
    fields = Adapter.next, Adapter.unicast, Adapter.type, Adapter.status
    assert [each.offset for each in fields] == [8, 24, 100, 104]
    assert (Adapter.gateway.offset, Adapter.ipv4_metric.offset) == (208, 216)
    assert (Address.next.offset, Address.sockaddr.offset) == (8, 16)


@runner
def test_the_adapter_of_the_default_route_of_the_runner_is_listed_with_its_gateway() -> (
    None
):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))
        address = probe.getsockname()[0]
    [found] = [each for each in home_adapters() if each.address == address]
    assert found.gateway
    assert found.metric > 0
