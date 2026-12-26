import ctypes
import sys

import pytest
from filter_test import MICROPHONE, ONE, Open
from filter_test import layout as layout
from filter_test import now as now
from filter_test import opened as opened
from filter_test import text as text

from ritmelli.audio.ring import target_of

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="a Windows DLL")


def handles() -> int:
    kernel, count = ctypes.WinDLL("kernel32"), ctypes.c_uint32()
    kernel.GetProcessHandleCount(ctypes.c_void_p(-1), ctypes.byref(count))
    return count.value


def test_1000_openings_of_a_microphone_change_no_sample_and_keep_no_handle(
    opened: Open,
) -> None:
    ring, bench = opened(MICROPHONE)
    ring.target(target_of(MICROPHONE))
    before = handles()
    for _ in range(1000):
        bench.unlock()
        bench.lock()
        assert bench.block(ONE) == (ONE.tolist(), False)
    assert 0 < before and handles() < before + 10
