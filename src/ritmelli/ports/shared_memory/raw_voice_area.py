import ctypes
import struct
from collections.abc import Callable
from pathlib import Path

from ritmelli import diagnostics
from ritmelli.audio.raw_voice.area import Area, AreaLayout
from ritmelli.audio.ring import Ring
from ritmelli.machine.protected_folder import OWNER_SECURITY_INFORMATION
from ritmelli.ports.shared_memory.run import Mapped, built, open_read_only, tick_ms

SYSTEM = bytes.fromhex("01 01 000000000005 12000000")
LOCAL_SERVICE = bytes.fromhex("01 01 000000000005 13000000")
OpenedArea = tuple[Area, Callable[[], None]]


def made_by_windows(handle: int) -> bool:
    """Whether SYSTEM or LOCAL SERVICE owns the map of this handle. When Windows does
    not tell the owner, the buffer keeps its zeros, which are neither."""
    held, needed = ctypes.create_string_buffer(88), ctypes.c_ulong()
    asked = ctypes.c_void_p(handle), OWNER_SECURITY_INFORMATION, held, len(held)
    ctypes.WinDLL("advapi32").GetKernelObjectSecurity(*asked, ctypes.byref(needed))
    [owner] = struct.unpack_from("<I", held, 4)
    return held.raw[owner : needed.value].startswith((SYSTEM, LOCAL_SERVICE))


def trusted(name: str, size: int) -> Mapped | None:
    """The map, when Windows made it and refuses this account a write. Its handle is
    open from the first step on, so the name goes on meaning the same map."""
    import _winapi

    mapped = open_read_only(name, size)
    if mapped is None:
        return None
    denied, access = False, _winapi.FILE_MAP_WRITE
    try:
        _winapi.CloseHandle(_winapi.OpenFileMapping(access, False, name))
    except OSError as error:
        denied = error.winerror == _winapi.ERROR_ACCESS_DENIED
    if not (denied and made_by_windows(mapped.handle)):
        mapped.close()
        return None
    return mapped


class AreaOpener:
    """Opens the raw voice area of this PC. The filter makes it only once a program uses
    a microphone, so whoever wants it asks `open` again until it gives one. With no
    layout file, or with one this app cannot read, it never does."""

    def __init__(self, abi: Path) -> None:
        self._layout: AreaLayout | None = None
        self._told = False
        try:
            text = (abi / "raw_voice.layout.json").read_text("utf-8")
            self._layout = AreaLayout.parse(text)
        except Exception as error:
            diagnostics.fault(error, "load")

    def open(self, ring: Ring) -> OpenedArea | None:
        """None with no area, and with one that is not trusted, not ready or of another
        version, which diagnostics is told once. The filter writes the magic, the first
        four bytes, last: an area with none there is only not ready yet."""
        layout = self._layout
        if layout is None:
            return None
        mapped = trusted(layout.map, layout.size)
        ready = mapped is not None and mapped.memory[:4].any()
        try:
            return built(mapped, lambda memory: Area(memory, layout, ring, tick_ms))
        except ValueError as error:
            if ready and not self._told:
                self._told = True
                diagnostics.fault(error, "load")
