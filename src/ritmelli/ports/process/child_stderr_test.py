import sys
import threading

import pytest

from ritmelli.ports.process.child import spawn_below_normal_with_stderr

SAYS_AND_HOLDS = "import sys; sys.stderr.write('said'); sys.stderr.flush(); input()"


@pytest.mark.timeout(5)
def test_the_output_carries_stderr_and_the_timeout_ends_the_child_on_a_daemon() -> None:
    before = set(threading.enumerate())
    child = spawn_below_normal_with_stderr([sys.executable, "-c", SAYS_AND_HOLDS], 0.3)
    started = set(threading.enumerate()) - before
    assert [thread.daemon for thread in started] == [True]
    assert child.stdout.read() == b"said"
    assert isinstance(child.wait(1.0), int)
    assert child.cause == "late"
