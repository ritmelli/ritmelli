import contextlib
import ctypes
import http.client
import time

INSTANCE = r"Local\Ritmelli-8799"
ERROR_ALREADY_EXISTS = 183
ASFW_ANY = -1
WAIT = 4.0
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


def bring_forward(port: int, /) -> bool:
    ctypes.WinDLL("user32").AllowSetForegroundWindow(ASFW_ANY)
    end = time.monotonic() + WAIT
    while left := max(end - time.monotonic(), 0):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=left)
        with (
            contextlib.suppress(OSError, http.client.HTTPException),
            contextlib.closing(connection),
        ):
            connection.request("POST", "/api/command/focus_window", body=b"{}")
            if connection.getresponse().status == 200:
                return True
        time.sleep(STEP)
    return False
