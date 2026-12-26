import gc
import subprocess
import sys
import threading
from collections.abc import Callable
from typing import Any, ClassVar

import pytest

from ritmelli.ports.win_volume import com, run

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows Core Audio")

UNPLUGGED = 0x88890004 - (1 << 32)
MAIN_END = """
import sys, threading
class Held:
    def __del__(self):
        print("released", threading.current_thread().name, "finalizing", sys.is_finalizing())
mine = threading.local()
mine.held = Held()
"""


class Held:
    def __init__(self, log: list[tuple[str, int]], pointer: Any = None) -> None:
        self.log, self.pointer = log, pointer
        log.append(("made", threading.get_ident()))

    def __del__(self) -> None:
        from _ctypes import COMError

        if self.pointer is not None:
            try:
                self.pointer.GetCount()
            except (COMError, OSError) as error:
                self.log.append((type(error).__name__, threading.get_ident()))
        self.log.append(("released", threading.get_ident()))


def ended(work: Callable[[], None], monkeypatch: pytest.MonkeyPatch) -> list[str]:
    failed = list[str]()
    monkeypatch.setattr(
        threading, "excepthook", lambda told: failed.append(told.exc_type.__name__)
    )
    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    return failed


def shown(capfd: pytest.CaptureFixture[str], *lines: object) -> None:
    with capfd.disabled():
        print("\nCHECK", *lines)


@pytest.mark.parametrize("fails", [False, True])
@pytest.mark.parametrize("with_com", [False, True])
def test_a_thread_that_ends_releases_what_its_local_holds(
    fails: bool,
    with_com: bool,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    com.enter_com()
    from comtypes import COMObject, ReturnHRESULT

    audio, mine, log = run.core_audio(), threading.local(), list[tuple[str, int]]()

    class Gone(COMObject):
        _com_interfaces_: ClassVar[list[Any]] = [audio.IMMDeviceCollection]

        def GetCount(self) -> int:
            log.append(("called", threading.get_ident()))
            raise ReturnHRESULT(UNPLUGGED, "unplugged")

    def work() -> None:
        com.enter_com()
        pointer = None
        if with_com:
            pointer = Gone().QueryInterface(audio.IMMDeviceCollection)
        mine.held = Held(log, pointer)
        if fails:
            raise ValueError

    gc.disable()
    try:
        failed = ended(work, monkeypatch)
        seen, alive = list(log), len(Gone._instances_)
    finally:
        gc.enable()
    shown(capfd, sys.version, "fails", fails, "com", with_com, seen, "alive", alive)
    assert failed == (["ValueError"] if fails else [])
    called = ["called", "COMError"] if with_com else []
    assert [what for what, _ in seen] == ["made", *called, "released"]
    assert len({thread for _, thread in seen}) == 1
    assert seen[0][1] != threading.get_ident()
    assert alive == 0


def test_a_local_dropped_by_another_thread_is_released_there(
    capfd: pytest.CaptureFixture[str],
) -> None:
    log, held, dropped = list[tuple[str, int]](), threading.Event(), threading.Event()
    owner = [threading.local()]

    def work() -> None:
        owner[0].held = Held(log)
        held.set()
        dropped.wait()

    thread = threading.Thread(target=work)
    thread.start()
    held.wait()
    owner.clear()
    seen = list(log)
    dropped.set()
    thread.join()
    shown(capfd, "dropped here", threading.get_ident(), "worker", thread.ident, seen)


def test_the_end_of_the_program(capfd: pytest.CaptureFixture[str]) -> None:
    done = subprocess.run(
        [sys.executable, "-c", MAIN_END], capture_output=True, text=True, timeout=8
    )
    shown(capfd, "end of the program", done.returncode, done.stdout, done.stderr)
