"""The dialog of an error nobody caught. The exe shows it with the interpreter lock
held, so while it is open no other thread of Python runs."""

import ctypes
from ctypes.wintypes import DWORD, HWND, UINT, WPARAM
from threading import Thread

EVERY_MS = 50
TURN_S = 0.01

_kept_for_windows: dict[int, object] = {}


def let_threads_run(until: Thread, /) -> None:
    """The dialog calls the timers of its thread, and this one gives the other threads a
    turn until the given one ends. Called on the thread that will show the dialog."""
    user32 = ctypes.WinDLL("user32")

    @ctypes.CFUNCTYPE(None, HWND, UINT, WPARAM, DWORD)
    def turn(_window: int | None, _message: int, timer: int, _time: int) -> None:
        until.join(TURN_S)
        if not until.is_alive():
            user32.KillTimer(None, WPARAM(timer))

    if until.is_alive():
        _kept_for_windows[user32.SetTimer(None, 0, EVERY_MS, turn)] = turn
