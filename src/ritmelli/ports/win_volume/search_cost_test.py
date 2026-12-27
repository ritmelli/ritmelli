import statistics
import sys
import time
from threading import Event
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows sound")


def spent(call: Any, times: int) -> str:
    took = list[float]()
    for _ in range(times):
        began = time.perf_counter()
        call()
        took.append(1000 * (time.perf_counter() - began))
    first, *rest = took
    return f"first {first:.2f} ms, then median {statistics.median(rest):.3f} ms, worst {max(rest):.2f} ms, of {len(rest)}"


def tried(call: Any) -> str:
    try:
        return str(call())
    except Exception as error:
        return f"{type(error).__name__}: {error}"


@pytest.mark.timeout(60)
def test_measure() -> None:
    from ritmelli.ports.win_volume import run
    from ritmelli.ports.win_volume.com import enter_com

    enter_com()

    def read_all(flow: int) -> int:
        found = run._active(run._enumerator(), flow)
        for each in found:
            run._guid(each)
            run._text(each, run.core_audio().bus)
        return len(found)

    def cpu(seconds: float) -> str:
        began, used, searches = time.perf_counter(), time.process_time(), 0
        while time.perf_counter() - began < seconds:
            run.MicMute().of(1)
            searches += 1
            Event().wait(0.02)
        return f"{searches} searches in {seconds} s, {100 * (time.process_time() - used) / seconds:.1f}% of one core"

    told = [
        f"microphones on: {tried(lambda: read_all(run.CAPTURE))}",
        f"outputs on: {tried(lambda: read_all(run.RENDER))}",
        f"one search, MicMute().of: gives {tried(lambda: run.MicMute().of(1))}; {tried(lambda: spent(lambda: run.MicMute().of(1), 200))}",
        f"the same over the outputs: {tried(lambda: spent(lambda: read_all(run.RENDER), 200))}",
        f"a wait of 20 ms: {tried(lambda: spent(lambda: Event().wait(0.02), 200))}",
        f"a search, a wait of 20 ms, again: {tried(lambda: cpu(5))}",
    ]
    pytest.fail("MEASURE\n" + "\n".join(f"MEASURE {line}" for line in told))
