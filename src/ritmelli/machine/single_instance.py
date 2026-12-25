import contextlib
import ctypes
import http.client
import json
import time
from collections.abc import Iterator, Mapping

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
) -> Iterator[int]:
    """The status of each answer to the command, sent again every STEP for `wait`
    seconds. A send with no answer gives none."""
    end = time.monotonic() + wait
    while left := max(end - time.monotonic(), 0):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=left)
        with (
            contextlib.suppress(OSError, http.client.HTTPException),
            contextlib.closing(connection),
        ):
            connection.request("POST", f"/api/command/{command}", json.dumps(args))
            yield connection.getresponse().status
        time.sleep(STEP)


def bring_forward(port: int, /) -> bool:
    ctypes.WinDLL("user32").AllowSetForegroundWindow(ASFW_ANY)
    return 200 in _sent(port, "focus_window", {}, WAIT)


def offer(port: int, invite: str, /) -> bool:
    """Gives the invite of a link to the app on this port. False is a refusal: its first
    answer, which ends the sending, was not 200. An app that is still opening has
    LINK_WAIT seconds to answer, and one that never does refused nothing."""
    statuses = _sent(port, "offer_session", {"invite": invite}, LINK_WAIT)
    return next(statuses, 200) == 200
