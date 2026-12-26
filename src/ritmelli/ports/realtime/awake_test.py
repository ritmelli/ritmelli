import ctypes
import sys
import time
from types import SimpleNamespace
from typing import Any

import pytest

from ritmelli.ports.realtime.run import awake


def test_awake_is_the_clock_that_stops_in_a_sleep_and_off_windows_the_only_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def query(out: Any) -> None:
        ctypes.cast(out, ctypes.POINTER(ctypes.c_ulonglong)).contents.value = 85_000_000

    kernel32 = SimpleNamespace(QueryUnbiasedInterruptTime=query)
    windll = SimpleNamespace(kernel32=kernel32)
    monkeypatch.setattr(ctypes, "windll", windll, raising=False)
    monkeypatch.setattr(time, "monotonic", lambda: 90.0)
    monkeypatch.setattr(sys, "platform", "win32")
    in_windows = awake()
    monkeypatch.setattr(sys, "platform", "linux")
    assert (in_windows, awake()) == (8.5, 90.0)


def test_awake_goes_on_as_fast_as_the_clock_of_a_pc_that_does_not_sleep() -> None:
    began, first = time.monotonic(), awake()
    time.sleep(0.1)
    last, ended = awake(), time.monotonic()
    assert 0.05 < last - first < ended - began + 0.05
