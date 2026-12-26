import ctypes
import os
import socket
import sys
from itertools import pairwise
from typing import Any

import pytest

from ritmelli.ports.network.run import Adapter, Address, Unicast, home_adapters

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
ERROR_NOT_FOUND = 1168
REAL = 0b101
ROUTER = ["192.168.0.1"]
ZEROTIER = ["25.255.255.254"]
runner = pytest.mark.skipif(
    os.environ.get("GITHUB_ACTIONS") != "true" or sys.platform != "win32",
    reason="a machine whose one route leaves by Ethernet",
)


class Windows:
    """iphlpapi.dll over adapters of (type, status, gateways, addresses with the length
    of their subnet), whose table grows once between two calls."""

    def __init__(self, *given: tuple[int, int, list[str], list[str]]) -> None:
        self.error = 0
        self.flags = dict.fromkeys(range(len(given)), REAL)
        self.asked: list[tuple[int, int, int]] = []
        self.needed = [8, ctypes.sizeof(Adapter)]
        self.kept: list[object] = []
        self.adapters = [
            Adapter(
                type=kind,
                status=status,
                gateway=self.listed(gateways),
                unicast=self.listed(addresses),
                ipv4_metric=10 * luid,
                luid=luid,
            )
            for luid, (kind, status, gateways, addresses) in enumerate(given)
        ]
        self.link(self.adapters)

    def listed(self, addresses: list[str]) -> int | None:
        made: list[Unicast] = []
        for address, _, prefix in (each.partition("/") for each in addresses):
            sockaddr = ctypes.create_string_buffer(bytes(4) + socket.inet_aton(address))
            self.kept.append(sockaddr)
            at = ctypes.addressof(sockaddr)
            made.append(Unicast(sockaddr=at, prefix=int(prefix or 0)))
        self.kept.append(made)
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

    def GetIfEntry2(self, asked: Any) -> int:
        row = ctypes.cast(asked, ctypes.POINTER(ctypes.c_uint8 * 1352)).contents
        luid = int.from_bytes(bytes(row), "little")
        row[1152] = self.flags.get(luid, REAL)
        return 0 if luid in self.flags else ERROR_NOT_FOUND


def test_only_the_home_addresses_of_ethernet_and_wifi_adapters_that_are_up_are_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    subnets = ["10.1.1.20/24", "192.168.0.11/25", "192.168.0.200/25"]
    windows = Windows(
        (VPN, UP, ROUTER, ["10.66.0.2/24"]),
        (ETHERNET, UP, ROUTER, ["26.1.2.3/8", "192.168.0.10/24", "169.254.7.7/16"]),
        (WIFI, UP, [], ["10.0.0.9/8", "172.16.0.1/16", "172.32.0.1/16"]),
        (WIFI, DOWN, ROUTER, ["192.168.0.12/24"]),
        (ETHERNET, LOWER_LAYER_DOWN, ROUTER, ["192.168.0.13/24"]),
        (PPP, UP, ROUTER, ["10.0.0.7/8"]),
        (MOBILE, UP, ROUTER, ["10.0.0.6/8"]),
        (ETHERNET, UP, ["172.31.0.1"], ["100.64.0.5/10", "172.31.255.254/16"]),
        (ETHERNET, UP, ZEROTIER, ["10.255.255.254/24", "9.255.255.254/8"]),
        (WIFI, UP, ["0.0.0.0"], ["172.15.255.254/16", "11.0.0.1/8", "10.0.0.8/8"]),
        (ETHERNET, UP, ["192.168.255.1"], ["192.168.255.254/24", "192.169.0.1/16"]),
        (WIFI, UP, ROUTER, ["192.167.255.254/16", "192.168.0.14/255"]),
        (ETHERNET, UP, [*ZEROTIER, *ROUTER], subnets),
        (WIFI, UP, ROUTER, subnets[::-1]),
    )
    windows.flags |= {7: 0b001, 8: 0b100, 9: 0b010, 10: 0xFF}
    del windows.flags[12]
    monkeypatch.setattr(ctypes, "WinDLL", {"iphlpapi": windows}.get, raising=False)
    assert home_adapters() == [
        ("192.168.0.10", 1, "192.168.0.1", True, 10),
        ("10.0.0.9", 2, None, True, 20),
        ("172.16.0.1", 2, None, True, 20),
        ("172.31.255.254", 7, "172.31.0.1", False, 70),
        ("10.255.255.254", 8, None, False, 80),
        ("10.0.0.8", 9, None, False, 90),
        ("192.168.255.254", 10, "192.168.255.1", True, 100),
        ("192.168.0.14", 11, None, True, 110),
        ("10.1.1.20", 12, None, False, 120),
        ("192.168.0.11", 12, "192.168.0.1", False, 120),
        ("192.168.0.200", 12, None, False, 120),
        ("192.168.0.200", 13, None, True, 130),
        ("192.168.0.11", 13, "192.168.0.1", True, 130),
        ("10.1.1.20", 13, None, True, 130),
    ]
    sizes = [0, 8, ctypes.sizeof(Adapter)]
    assert windows.asked == [(2, 0x80, size) for size in sizes]


def test_no_adapter_is_listed_when_windows_answers_with_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows = Windows((ETHERNET, UP, ROUTER, ["192.168.0.10/24"]))
    windows.error = ERROR_NO_DATA
    monkeypatch.setattr(ctypes, "WinDLL", {"iphlpapi": windows}.get, raising=False)
    assert home_adapters() == []


def test_each_field_read_sits_where_the_headers_of_windows_put_it() -> None:
    fields = Adapter.next, Adapter.unicast, Adapter.type, Adapter.status
    assert [each.offset for each in fields] == [8, 24, 100, 104]
    fields = Adapter.gateway, Adapter.ipv4_metric, Adapter.luid
    assert [each.offset for each in fields] == [208, 216, 224]
    fields = Address.next, Address.sockaddr, Unicast.prefix
    assert [each.offset for each in fields] == [8, 16, 56]


@runner
def test_the_adapter_of_the_default_route_of_the_runner_is_real_and_has_its_gateway() -> (
    None
):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))
        address = probe.getsockname()[0]
    [found] = [each for each in home_adapters() if each.address == address]
    assert found.gateway
    assert found.hardware
    assert found.metric > 0
