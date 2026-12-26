"""The dialog of an error nobody caught. The exe shows it with the interpreter lock
held, so while it is open no other thread of Python runs."""

import ctypes
import time

EVERY_MS = 50
TURN_S = 0.01


@ctypes.CFUNCTYPE(None)
def _turn() -> None:
    time.sleep(TURN_S)


def let_threads_run() -> None:
    """The dialog calls the timers of its thread, and this one gives the other threads
    a turn. Called on the thread that will show the dialog."""
    ctypes.WinDLL("user32").SetTimer(None, 0, EVERY_MS, _turn)
