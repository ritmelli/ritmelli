import contextlib
import ctypes
import http.client
import json
import time
from collections.abc import Iterator, Mapping

INSTANCE = r"Local\Ritmelli-8799"
ERROR_ALREADY_EXISTS = 183
ASFW_ANY = -1
WAIT = 4.0
LINK_WAIT = 20.0
STEP = 0.5


class Claim:
    def __init__(self, kernel: ctypes.CDLL, handle: int, /) -> None:
        self._kernel = kernel
        self._handle: int | None = handle

    def release(self) -> None:
        if self._handle is not None:
            self._kernel.CloseHandle(ctypes.c_void_p(self._handle))
            self._handle = None


def claim(name: str, /) -> Claim | None:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel.CreateMutexW(None, False, name)
    error = ctypes.get_last_error()
    if not handle:
        raise ctypes.WinError(error)
    held = Claim(kernel, handle)
    if error == ERROR_ALREADY_EXISTS:
        held.release()
        return None
    return held


def _sent(
    port: int, command: str, args: Mapping[str, str], wait: float, /
) -> Iterator[int | None]:
    """The status of the answer to each send of the command, or None for a send with no
    answer. It goes out again every STEP, for `wait` seconds in all."""
    path, body = f"/api/command/{command}", json.dumps(args)
    end = time.monotonic() + wait
    while left := max(end - time.monotonic(), 0):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=left)
        status = None
        with (
            contextlib.suppress(OSError, http.client.HTTPException),
            contextlib.closing(connection),
        ):
            connection.request("POST", path, body)
            status = connection.getresponse().status
        yield status
        time.sleep(min(STEP, max(end - time.monotonic(), 0)))


def bring_forward(port: int, /) -> bool:
    ctypes.WinDLL("user32").AllowSetForegroundWindow(ASFW_ANY)
    return 200 in _sent(port, "focus_window", {}, WAIT)


def offer(port: int, invite: str, lock: str, /) -> bool | None:
    """Gives the invite of a link to the app on this port, which holds this lock. False
    is a refusal: its first answer, which ends the sending, was not 200. None is an app
    that closed before it answered: this process now holds the lock. An app that is
    still opening has LINK_WAIT seconds to answer, and one that never does refused
    nothing."""
    for status in _sent(port, "offer_session", {"invite": invite}, LINK_WAIT):
        if status is not None:
            return status == 200
        if claim(lock) is not None:
            return None
    return True if claim(lock) is None else None
