import subprocess
import sys
import threading

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.ports.process import child as process
from ritmelli.ports.process.child import Child, open_child
from ritmelli.ports.process.child_exit_test import WORKS_ON, lived
from ritmelli.ports.process.child_test import FOREVER


@pytest.mark.timeout(5)
def test_a_child_with_no_timeout_has_no_thread_that_only_waits_for_its_end() -> None:
    before = set(threading.enumerate())
    child = open_child(
        [sys.executable, "-c", FOREVER], lambda _: None, lambda _: None, None
    )
    started = set(threading.enumerate()) - before
    child.kill()
    assert len(started) == 2


@pytest.mark.timeout(10)
@pytest.mark.parametrize("most", [0, 1, 2])
def test_when_a_thread_does_not_start_the_child_ends_and_that_error_comes_up(
    most: int, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    start, refused = threading.Thread.start, RuntimeError("can't start new thread")
    children, started = list[Child](), list[threading.Thread]()
    heard = list[str | None]()

    def start_or_refuse(thread: threading.Thread) -> None:
        if len(started) == most:
            raise refused
        start(thread)
        started.append(thread)

    def kept(popen: subprocess.Popen[bytes]) -> Child:
        children.append(Child(popen))
        return children[-1]

    monkeypatch.setattr(threading.Thread, "start", start_or_refuse)
    monkeypatch.setattr(process, "Child", kept)
    with pytest.raises(RuntimeError) as raised:
        lived([WORKS_ON, "--source"], Child.close, heard.append, timeout=60)
    [child] = children
    assert (raised.value is refused, child.wait(5) is None) == (True, False)
    with pytest.raises(ValueError, match="closed file"):
        child.send("")
    for each in started:
        each.join(5)
    assert (len(started), recorded, heard) == (most, [], [])
