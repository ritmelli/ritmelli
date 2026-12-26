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


def _opened(name: str, size: int, rights: int, access: int) -> Mapped | None:
    import _winapi

    try:
        handle = _winapi.OpenFileMapping(rights, False, name)
    except OSError:
        return None
    try:
        view = _winapi.MapViewOfFile(handle, access, 0, 0, size)
    except OSError:
        _winapi.CloseHandle(handle)
        return None
    return Mapped(handle, view, size)


def open_existing(name: str, size: int) -> Mapped | None:
    import _winapi

    access = _winapi.FILE_MAP_READ | _winapi.FILE_MAP_WRITE
    return _opened(name, size, access, access)


def open_read_only(name: str, size: int) -> Mapped | None:
    import _winapi

    mapped = _opened(name, size, _winapi.GENERIC_READ, _winapi.FILE_MAP_READ)
    if mapped is not None:
        mapped.memory.flags.writeable = False
    return mapped


def open_mapped[T](
    name: str, size: int, build: Callable[[NDArray[np.uint8]], T]
) -> tuple[T, Callable[[], None]] | None:
    return built(open_existing(name, size), build)


def built[T](
    mapped: Mapped | None, build: Callable[[NDArray[np.uint8]], T]
) -> tuple[T, Callable[[], None]] | None:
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
