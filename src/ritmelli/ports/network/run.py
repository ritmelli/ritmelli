import ctypes
import socket
from collections import Counter
from collections.abc import Iterator
from ipaddress import IPv4Address, IPv4Interface, IPv4Network
from typing import NamedTuple

ERROR_BUFFER_OVERFLOW = 111
GAA_FLAG_INCLUDE_GATEWAYS = 0x80
IF_TYPE_ETHERNET_CSMACD = 6
IF_TYPE_IEEE80211 = 71
IF_OPER_STATUS_UP = 1
SIN_ADDR = 4
MIB_IF_ROW2_WORDS = 169
MIB_IF_ROW2_FLAGS = 1152
HARDWARE_INTERFACE_AND_CONNECTOR_PRESENT = 0b101
HOME_NETWORKS = tuple(
    IPv4Network(each) for each in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


class HomeAdapter(NamedTuple):
    """An address of a home network, and the adapter that has it. The first three fields
    tell a network from another that gives the same address. gateway is the one in
    the subnet of that address: ZeroTier says it is Ethernet, and its gateway is
    25.255.255.254. hardware is False for what Windows does not say is a real card.
    shared says that another adapter that is up, of any type, has the address too."""

    address: str
    adapter: int
    gateway: str | None
    hardware: bool
    metric: int
    shared: bool


class Address(ctypes.Structure):
    """The start of IP_ADAPTER_UNICAST_ADDRESS_LH and IP_ADAPTER_GATEWAY_ADDRESS_LH."""

    _fields_ = [
        ("length_and_flags", ctypes.c_uint32 * 2),
        ("next", ctypes.c_void_p),
        ("sockaddr", ctypes.c_void_p),
    ]


class Unicast(Address):
    """IP_ADAPTER_UNICAST_ADDRESS_LH, whose prefix is the length of the subnet."""

    _fields_ = [
        ("sockaddr_length_to_lease", ctypes.c_uint32 * 8),
        ("prefix", ctypes.c_uint8),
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
        ("ipv6_metric", ctypes.c_uint32),
        ("luid", ctypes.c_uint64),
    ]


def _linked[T: ctypes.Structure](kind: type[T], at: int | None, /) -> Iterator[T]:
    while at:
        each = kind.from_address(at)
        yield each
        at = each.next


def _ip(each: Address, /) -> IPv4Address:
    return IPv4Address(ctypes.string_at(each.sockaddr + SIN_ADDR, 4))


def _gateway(adapter: Adapter, unicast: Unicast, /) -> str | None:
    subnet = IPv4Interface((_ip(unicast), min(unicast.prefix, 32))).network
    gateways = map(_ip, _linked(Address, adapter.gateway))
    return next((str(each) for each in gateways if each in subnet), None)


def _hardware(windows: ctypes.CDLL, luid: int, /) -> bool:
    row = (ctypes.c_uint64 * MIB_IF_ROW2_WORDS)(luid)
    if windows.GetIfEntry2(row):
        return False
    real = HARDWARE_INTERFACE_AND_CONNECTOR_PRESENT
    return bytes(row)[MIB_IF_ROW2_FLAGS] & real == real


def _home(address: IPv4Address, /) -> bool:
    return any(address in network for network in HOME_NETWORKS)


def home_adapters() -> list[HomeAdapter]:
    """Each address of a home network this PC has now on an Ethernet or Wi-Fi adapter
    that is up. The list is empty when Windows answers with an error."""
    windows = ctypes.WinDLL("iphlpapi")
    read = windows.GetAdaptersAddresses
    size = ctypes.c_uint32()
    table = ctypes.create_string_buffer(0)
    asked = socket.AF_INET, GAA_FLAG_INCLUDE_GATEWAYS, None
    while (error := read(*asked, table, ctypes.byref(size))) == ERROR_BUFFER_OVERFLOW:
        table = ctypes.create_string_buffer(size.value)
    if error:
        return []
    linked = _linked(Adapter, ctypes.addressof(table))
    up = [each for each in linked if each.status == IF_OPER_STATUS_UP]
    owners = Counter(_ip(one) for each in up for one in _linked(Unicast, each.unicast))
    return [
        HomeAdapter(
            str(address),
            adapter.luid,
            _gateway(adapter, unicast),
            hardware,
            adapter.ipv4_metric,
            owners[address] > 1,
        )
        for adapter in up
        if adapter.type in (IF_TYPE_ETHERNET_CSMACD, IF_TYPE_IEEE80211)
        for hardware in [_hardware(windows, adapter.luid)]
        for unicast in _linked(Unicast, adapter.unicast)
        if _home(address := _ip(unicast))
    ]
