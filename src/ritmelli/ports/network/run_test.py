import ctypes
import os
import socket
import sys
from itertools import pairwise
from typing import Any

import pytest

from ritmelli.ports.network.run import Adapter, HomeAdapter, Unicast, home_adapters

ETHERNET = 6
WIFI = 71
VPN = 53
UP = 1
DOWN = 2
OVERFLOW = 111
ERROR_NO_DATA = 232
runner = pytest.mark.skipif(
    os.environ.get("GITHUB_ACTIONS") != "true" or sys.platform != "win32",
    reason="a machine whose one route leaves by Ethernet",
)


class Windows:
    """GetAdaptersAddresses over adapters of (type, status, gateway, addresses)."""

    def __init__(self, *given: tuple[int, int, bool, list[str]]) -> None:
        self.error = 0
        self.asked: list[tuple[int, int, int]] = []
        self.sockaddrs = [
            [ctypes.create_string_buffer(bytes(4) + socket.inet_aton(a)) for a in each]
            for *_, each in given
        ]
        self.unicasts = [
            [Unicast(sockaddr=ctypes.addressof(each)) for each in row]
            for row in self.sockaddrs
        ]
        self.adapters = [
            Adapter(
                unicast=ctypes.addressof(row[0]),
                type=kind,
                status=status,
                gateway=gateway or None,
                ipv4_metric=metric,
            )
            for metric, ((kind, status, gateway, _), row) in enumerate(
                zip(given, self.unicasts, strict=True)
            )
        ]
        for row in (*self.unicasts, self.adapters):
            for each, after in pairwise(row):
                each.next = ctypes.addressof(after)

    def GetAdaptersAddresses(self, *asked: Any) -> int:
        family, flags, _, table, size = asked
        self.asked.append((family, flags, len(table)))
        needed = ctypes.sizeof(Adapter)
        given = ctypes.cast(size, ctypes.POINTER(ctypes.c_uint32)).contents
        if given.value < needed:
            given.value = needed
            return OVERFLOW
        ctypes.memmove(table, ctypes.addressof(self.adapters[0]), needed)
        return self.error


def test_only_the_home_addresses_of_ethernet_and_wifi_adapters_that_are_up_are_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows = Windows(
        (VPN, UP, True, ["10.66.0.2"]),
        (ETHERNET, UP, True, ["26.1.2.3", "192.168.0.10", "169.254.7.7"]),
        (WIFI, UP, False, ["10.0.0.9", "172.16.0.1", "172.32.0.1"]),
        (WIFI, DOWN, True, ["192.168.0.12"]),
        (ETHERNET, UP, True, ["100.64.0.5", "172.31.255.254"]),
    )
    monkeypatch.setattr(ctypes, "WinDLL", {"iphlpapi": windows}.get, raising=False)
    assert home_adapters() == [
        HomeAdapter("192.168.0.10", True, 1),
        HomeAdapter("10.0.0.9", False, 2),
        HomeAdapter("172.16.0.1", False, 2),
        HomeAdapter("172.31.255.254", True, 4),
    ]
    assert windows.asked == [(2, 0x80, 0), (2, 0x80, ctypes.sizeof(Adapter))]


def test_no_adapter_is_listed_when_windows_answers_with_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows = Windows((ETHERNET, UP, True, ["192.168.0.10"]))
    windows.error = ERROR_NO_DATA
    monkeypatch.setattr(ctypes, "WinDLL", {"iphlpapi": windows}.get, raising=False)
    assert home_adapters() == []


def test_each_field_read_sits_where_the_iphlpapi_header_of_windows_puts_it() -> None:
    fields = Adapter.next, Adapter.unicast, Adapter.type, Adapter.status
    assert [each.offset for each in fields] == [8, 24, 100, 104]
    assert (Adapter.gateway.offset, Adapter.ipv4_metric.offset) == (208, 216)
    assert (Unicast.next.offset, Unicast.sockaddr.offset) == (8, 16)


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
