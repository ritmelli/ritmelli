import ctypes
import socket
from collections.abc import Iterator
from ipaddress import IPv4Address, IPv4Network
from typing import NamedTuple

ERROR_BUFFER_OVERFLOW = 111
GAA_FLAG_INCLUDE_GATEWAYS = 0x80
IF_TYPE_ETHERNET_CSMACD = 6
IF_TYPE_IEEE80211 = 71
IF_OPER_STATUS_UP = 1
SIN_ADDR = 4
HOME_NETWORKS = tuple(
    IPv4Network(each) for each in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


class HomeAdapter(NamedTuple):
    address: str
    gateway: bool
    metric: int


class Unicast(ctypes.Structure):
    """The start of IP_ADAPTER_UNICAST_ADDRESS_LH."""

    _fields_ = [
        ("length_and_flags", ctypes.c_uint32 * 2),
        ("next", ctypes.c_void_p),
        ("sockaddr", ctypes.c_void_p),
    ]


class Adapter(ctypes.Structure):
    """The start of IP_ADAPTER_ADDRESSES_LH."""

    _fields_ = [
        ("length_and_index", ctypes.c_uint32 * 2),
        ("next", ctypes.c_void_p),
        ("name", ctypes.c_void_p),
        ("unicast", ctypes.c_void_p),
        ("anycast_to_friendly_name", ctypes.c_void_p * 6),
        ("physical_address", ctypes.c_ubyte * 8),
        ("physical_address_length_to_mtu", ctypes.c_uint32 * 3),
        ("type", ctypes.c_uint32),
        ("status", ctypes.c_uint32),
        ("ipv6_index_and_zones", ctypes.c_uint32 * 17),
        ("prefix", ctypes.c_void_p),
        ("transmit_and_receive_speed", ctypes.c_uint64 * 2),
        ("wins_server", ctypes.c_void_p),
        ("gateway", ctypes.c_void_p),
        ("ipv4_metric", ctypes.c_uint32),
    ]


def _linked[T: ctypes.Structure](kind: type[T], at: int | None, /) -> Iterator[T]:
    while at:
        each = kind.from_address(at)
        yield each
        at = each.next


def home_adapters() -> list[HomeAdapter]:
    """Each address of a home network this PC has now on an Ethernet or Wi-Fi adapter
    that is up. The list is empty when Windows answers with an error."""
    read = ctypes.WinDLL("iphlpapi").GetAdaptersAddresses
    size = ctypes.c_uint32()
    table = ctypes.create_string_buffer(0)
    asked = socket.AF_INET, GAA_FLAG_INCLUDE_GATEWAYS, None
    while (error := read(*asked, table, ctypes.byref(size))) == ERROR_BUFFER_OVERFLOW:
        table = ctypes.create_string_buffer(size.value)
    if error:
        return []
    return [
        HomeAdapter(str(address), bool(adapter.gateway), adapter.ipv4_metric)
        for adapter in _linked(Adapter, ctypes.addressof(table))
        if adapter.type in (IF_TYPE_ETHERNET_CSMACD, IF_TYPE_IEEE80211)
        and adapter.status == IF_OPER_STATUS_UP
        for unicast in _linked(Unicast, adapter.unicast)
        for address in [IPv4Address(ctypes.string_at(unicast.sockaddr + SIN_ADDR, 4))]
        if any(address in network for network in HOME_NETWORKS)
    ]
