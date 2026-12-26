import ctypes
import sys
import time
from collections.abc import Callable, Iterator
from ctypes import wintypes
from threading import Event, Thread
from unittest.mock import Mock, call

import pytest

from ritmelli.machine import error_dialog

TURNS = 50
WAIT_MS = 100
TIMER = 0x10
TAKEN = 1


@pytest.fixture
def ran() -> Iterator[Callable[[], bool]]:
    """Whether another thread ran since the test asked for the first time. Python never
    takes the interpreter lock from the thread of the test: only a turn gives it."""
    before = sys.getswitchinterval()
    sys.setswitchinterval(60)
    asked, done = Event(), Event()

    def other() -> None:
        asked.wait()
        done.set()

    def answer() -> bool:
        asked.set()
        return done.is_set()

    thread = Thread(target=other, daemon=True)
    thread.start()
    yield answer
    asked.set()
    sys.setswitchinterval(before)
    thread.join()


def test_the_timer_of_the_dialog_lets_another_thread_run(
    ran: Callable[[], bool], monkeypatch: pytest.MonkeyPatch
) -> None:
    dll, slept = Mock(), Mock(side_effect=time.sleep)
    monkeypatch.setattr(time, "sleep", slept)
    monkeypatch.setattr(ctypes, "WinDLL", dll, raising=False)
    error_dialog.let_threads_run()
    assert dll.call_args_list == [call("user32")]
    [asked] = dll.return_value.SetTimer.call_args_list
    *when, timer = asked.args
    address = ctypes.cast(timer, ctypes.c_void_p).value
    assert address
    turn = ctypes.PYFUNCTYPE(None)(address)
    assert (when, ran()) == ([None, 0, 50], False)
    assert any(turn() or ran() for _ in range(TURNS))
    assert slept.call_args == call(0.01)


@pytest.mark.skipif(sys.platform != "win32", reason="the timers of Windows")
def test_a_message_loop_with_the_interpreter_lock_held_lets_another_thread_run(
    ran: Callable[[], bool],
) -> None:
    user32, message = ctypes.PyDLL("user32"), wintypes.MSG()

    def turn() -> None:
        user32.MsgWaitForMultipleObjects(0, None, False, WAIT_MS, TIMER)
        if user32.PeekMessageW(ctypes.byref(message), None, 0, 0, TAKEN):
            user32.DispatchMessageW(ctypes.byref(message))

    error_dialog.let_threads_run()
    assert not ran()
    assert any(turn() or ran() for _ in range(TURNS))
    user32.KillTimer(None, message.wParam)
