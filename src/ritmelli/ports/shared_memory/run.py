import ctypes
from collections.abc import Callable
from functools import cache

import numpy as np
from numpy.typing import NDArray


class Mapped:
    def __init__(self, handle: int, view: int, size: int) -> None:
        self.handle = handle
        self.memory = np.frombuffer((ctypes.c_char * size).from_address(view), np.uint8)
        self._view = view

    def close(self) -> None:
        import _winapi

        if self._view:
            ctypes.WinDLL("kernel32").UnmapViewOfFile(ctypes.c_void_p(self._view))
            _winapi.CloseHandle(self.handle)
            self._view = 0


def open_existing(name: str, size: int) -> Mapped | None:
    import _winapi

    access = _winapi.FILE_MAP_READ | _winapi.FILE_MAP_WRITE
    try:
        handle = _winapi.OpenFileMapping(access, False, name)
    except OSError:
        return None
    try:
        view = _winapi.MapViewOfFile(handle, access, 0, 0, size)
    except OSError:
        _winapi.CloseHandle(handle)
        return None
    return Mapped(handle, view, size)


def open_read_only(name: str, size: int) -> Mapped | None:
    import _winapi

    try:
        handle = _winapi.OpenFileMapping(_winapi.GENERIC_READ, False, name)
    except OSError:
        return None
    try:
        view = _winapi.MapViewOfFile(handle, _winapi.FILE_MAP_READ, 0, 0, size)
    except OSError:
        _winapi.CloseHandle(handle)
        return None
    mapped = Mapped(handle, view, size)
    mapped.memory.flags.writeable = False
    return mapped


def open_mapped[T](
    name: str, size: int, build: Callable[[NDArray[np.uint8]], T]
) -> tuple[T, Callable[[], None]] | None:
    mapped = open_existing(name, size)
    if mapped is None:
        return None
    try:
        return build(mapped.memory), mapped.close
    except ValueError:
        mapped.close()
        raise


@cache
def _get_tick_count64() -> Callable[[], int]:
    kernel = ctypes.WinDLL("kernel32")
    return ctypes.WINFUNCTYPE(ctypes.c_uint64)(("GetTickCount64", kernel))


def tick_ms() -> int:
    return _get_tick_count64()()
