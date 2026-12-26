import ctypes
import sys
from collections.abc import Iterator
from ctypes.wintypes import DWORD, HWND, MSG, UINT, WPARAM
from threading import Timer
from unittest.mock import Mock
from weakref import ref

import pytest

from ritmelli.machine import error_dialog

BEATS = 20
WM_TIMER = 0x113


@pytest.fixture
def other() -> Iterator[Timer]:
    """A thread that ends after its cancel, once it gets a turn. Python never takes the
    interpreter lock from the thread of the test: only a turn gives it."""
    before = sys.getswitchinterval()
    sys.setswitchinterval(60)
    thread = Timer(60, print)
    thread.start()
    yield thread
    thread.cancel()
    sys.setswitchinterval(before)
    thread.join()


def test_the_timer_gives_the_other_thread_turns_until_it_ends(
    other: Timer, monkeypatch: pytest.MonkeyPatch
) -> None:
    dll = Mock()
    monkeypatch.setattr(ctypes, "WinDLL", {"user32": dll}.get, raising=False)
    error_dialog.let_threads_run(other)
    asked, kept = dll.SetTimer.call_args.args[:2], ref(dll.SetTimer.call_args.args[3])
    dll.reset_mock()
    given = kept()
    assert given and asked == (None, 0)
    turn = ctypes.cast(given, ctypes.PYFUNCTYPE(None, HWND, UINT, WPARAM, DWORD))
    beat = None, WM_TIMER, sys.maxsize, 0
    assert not any(turn(*beat) or dll.KillTimer.called for _ in range(BEATS))
    other.cancel()
    assert any(turn(*beat) or not other.is_alive() for _ in range(BEATS))
    [(window, timer)] = [call.args for call in dll.KillTimer.call_args_list]
    assert (window, timer.value) == (None, sys.maxsize)
    error_dialog.let_threads_run(other)
    assert not dll.SetTimer.called


@pytest.mark.skipif(sys.platform != "win32", reason="the timers of Windows")
def test_a_message_loop_with_the_interpreter_lock_held_beats_until_the_thread_ends(
    other: Timer,
) -> None:
    user32, kernel32 = ctypes.PyDLL("user32"), ctypes.PyDLL("kernel32")
    message = ctypes.byref(MSG())

    def beat() -> bool:
        kernel32.Sleep(100)
        if came := user32.PeekMessageW(message, None, WM_TIMER, WM_TIMER, True):
            user32.DispatchMessageW(message)
        return bool(came)

    error_dialog.let_threads_run(other)
    assert any(beat() for _ in range(BEATS)) and other.is_alive()
    other.cancel()
    assert any(beat() and not other.is_alive() for _ in range(BEATS))
    assert not any(beat() for _ in range(5))
