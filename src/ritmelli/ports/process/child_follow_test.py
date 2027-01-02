import subprocess
import threading

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.ports.process import child as process
from ritmelli.ports.process.child import Child
from ritmelli.ports.process.child_exit_test import WORKS_ON, lived


class FewThreads(list[threading.Thread]):
    """The threads that started: the one after `most` of them is refused."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, most: int) -> None:
        super().__init__()
        self.refused = RuntimeError("can't start new thread")
        start = threading.Thread.start

        def start_or_refuse(thread: threading.Thread) -> None:
            if len(self) == most:
                raise self.refused
            start(thread)
            self.append(thread)

        monkeypatch.setattr(threading.Thread, "start", start_or_refuse)


@pytest.mark.timeout(10)
@pytest.mark.parametrize("most", [0, 1, 2])
def test_when_a_thread_does_not_start_the_child_ends_and_that_error_comes_up(
    most: int, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    children, heard = list[Child](), list[str | None]()

    def kept(popen: subprocess.Popen[bytes]) -> Child:
        children.append(Child(popen))
        return children[-1]

    monkeypatch.setattr(process, "Child", kept)
    started = FewThreads(monkeypatch, most)
    with pytest.raises(RuntimeError) as raised:
        lived([WORKS_ON, "--source"], Child.close, heard.append, timeout=60)
    [child] = children
    assert (raised.value is started.refused, child.wait(5) is None) == (True, False)
    with pytest.raises(ValueError, match="closed file"):
        child.send("")
    for each in started:
        each.join(5)
    assert (len(started), recorded, heard) == (most, [], [])
