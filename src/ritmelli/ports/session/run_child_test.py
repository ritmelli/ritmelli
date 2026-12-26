import sys
import threading
import time
from collections.abc import Iterator
from queue import SimpleQueue
from typing import Any

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel import Event
from ritmelli.ports.process.child import Child, open_child
from ritmelli.ports.session import run
from ritmelli.ports.session.effects import (
    CloseSession,
    SessionEnded,
    SessionLinked,
    SessionVoiceChanged,
    SetSessionVoice,
)
from ritmelli.ports.session.run_test import ASKED, INVITE, prepare_with

ECHOES = """
import json, sys
print("voice", "-".join(sorted(json.loads(sys.stdin.readline()))), flush=True)
for line in sys.stdin:
    if line == "stop\\n":
        sys.exit(3)
    print("voice", line.strip().replace(" ", "-"), flush=True)
"""
DEAF = "import time; print('linked', flush=True); time.sleep(60)"
SPILLS = """
import sys
from ritmelli import diagnostics
diagnostics.to_stderr()
given = sys.stdin.readline()
print(given, end="")
sys.stderr.write(given)
diagnostics.fault(ValueError(given), "link")
"""
pytestmark = pytest.mark.timeout(20)


class Opened(list[Child]):
    script = ""

    def __init__(self) -> None:
        super().__init__()
        self.events = SimpleQueue[Event]()

    def open(self, _: list[str], *rest: Any) -> Child:
        self.append(open_child([sys.executable, "-c", self.script], *rest))
        return self[-1]

    def start(self, script: str) -> Child:
        self.script = script
        run.open_session(ASKED, self.events.put)
        return self[-1]

    def heard(self) -> Event:
        return self.events.get(timeout=10)


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> Iterator[Opened]:
    each = Opened()
    prepare_with(monkeypatch, each.open)
    yield each
    for child in each:
        child.kill()


def test_a_child_gets_its_setup_then_each_order_and_the_next_session_ends_it(
    opened: Opened,
) -> None:
    first = opened.start(ECHOES)
    for on in (True, False):
        run.set_session_voice(SetSessionVoice(on), opened.events.put)
    setup = "abi-app-invite-port-relay-remote-voice"
    assert [opened.heard() for _ in range(3)] == [
        SessionVoiceChanged(ASKED, said) for said in (setup, "voice-on", "voice-off")
    ]
    second = opened.start(ECHOES)
    assert (first.wait(0), second.wait(0)) == (3, None)
    run.stop()
    assert second.wait(0) == 0


def test_a_child_deaf_to_stop_is_killed_after_the_stop_time(
    opened: Opened, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "SESSION_STOP_S", 0.5)
    deaf = opened.start(DEAF)
    assert opened.heard() == SessionLinked(ASKED)
    began = time.monotonic()
    run.close_session(CloseSession(), opened.events.put)
    assert time.monotonic() - began >= 0.45
    assert deaf.wait(0) is not None


def test_a_child_that_quits_crashes_once_and_what_it_spills_stays_out_of_the_log(
    opened: Opened, recorded: Told, capsys: pytest.CaptureFixture[str]
) -> None:
    before = set(threading.enumerate())
    quits = opened.start(SPILLS)
    for reader in set(threading.enumerate()) - before:
        reader.join(10)
    assert quits.wait(10) == 0
    run.set_session_voice(SetSessionVoice(True), opened.events.put)
    run.close_session(CloseSession(), opened.events.put)
    assert opened.heard() == SessionEnded(ASKED, "crashed")
    assert opened.events.empty()
    assert capsys.readouterr().err == "session: unknown line\n" * 2
    [fault] = recorded
    assert (fault["process"], fault["where"]) == ("session", "link")
    assert INVITE not in repr(fault)
