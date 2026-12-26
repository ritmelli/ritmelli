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
PPP = 23
MOBILE = 243
UP = 1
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

    def GetIfEntry2(self, row: Any) -> int:
        luid = int.from_bytes(bytes(row), "little")
        assert ctypes.sizeof(row) == 1352
        ctypes.memset(ctypes.addressof(row) + 1152, self.flags.get(luid, REAL), 1)
        return 0 if luid in self.flags else ERROR_NOT_FOUND


def test_only_the_home_addresses_of_ethernet_and_wifi_adapters_that_are_up_are_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    subnets = ["10.1.1.20/24", "192.168.0.11/25", "192.168.0.200/25"]
    windows = Windows(
        (ETHERNET, LOWER_LAYER_DOWN, ROUTER, ["192.168.0.13/24", "192.168.0.14/24"]),
        (PPP, UP, ROUTER, ["10.0.0.7/8", "172.16.0.1/32"]),
        (MOBILE, UP, ROUTER, ["10.0.0.6/8", "192.168.255.254/32"]),
        (ETHERNET, UP, ["172.31.0.1"], ["172.31.255.254/16"]),
        (ETHERNET, UP, ZEROTIER, ["10.255.255.254/24"]),
        (WIFI, UP, [], ["172.15.255.254/16", "11.0.0.1/8", "172.16.0.1/16"]),
        (ETHERNET, UP, ["192.168.255.1"], ["192.168.255.254/24", "192.169.0.1/16"]),
        (WIFI, UP, ROUTER, ["192.168.0.14/255"]),
        (ETHERNET, UP, [*ZEROTIER, *ROUTER], subnets),
    )
    windows.flags |= {3: 0b001, 4: 0b100, 6: 0xFF}
    del windows.flags[8]
    monkeypatch.setattr(ctypes, "WinDLL", {"iphlpapi": windows}.get, raising=False)
    assert home_adapters() == [
        ("172.31.255.254", 3, "172.31.0.1", False, 30, False),
        ("10.255.255.254", 4, None, False, 40, False),
        ("172.16.0.1", 5, None, True, 50, True),
        ("192.168.255.254", 6, "192.168.255.1", True, 60, True),
        ("192.168.0.14", 7, None, True, 70, False),
        ("10.1.1.20", 8, None, False, 80, False),
        ("192.168.0.11", 8, "192.168.0.1", False, 80, False),
        ("192.168.0.200", 8, None, False, 80, False),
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
