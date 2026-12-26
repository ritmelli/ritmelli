import threading
import time
from queue import SimpleQueue
from unittest.mock import MagicMock, call

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel import Event
from ritmelli.ports.session import run
from ritmelli.ports.session.effects import SessionEnded, SessionLinked, SetSessionVoice
from ritmelli.ports.session.run_test import ASKED, QUIET, SETUP, Opened

DEAF = "import time; print('linked', flush=True); time.sleep(10)"
SPILLS = """
import sys
from ritmelli import diagnostics
diagnostics.to_stderr()
given = sys.stdin.readline()
print(given, end="")
sys.stderr.write(given + "linked\\n")
diagnostics.fault(ValueError(given), "Link")
"""
pytestmark = pytest.mark.timeout(20)


def test_a_child_that_never_reads_holds_no_order_and_is_killed_after_the_stop_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    run.prepare(SETUP._replace(abi="a" * 100_000), lambda: True)
    for close in (opened.close, run.stop):
        deaf = opened.start(DEAF)
        run.set_session_voice(SetSessionVoice(False), opened.events.put)
        assert opened.heard() == SessionLinked(ASKED)
        assert deaf.wait(0) is None
        began = time.monotonic()
        close()
        assert 1.9 < time.monotonic() - began < 3
        assert (deaf.wait(0) is None, deaf.cause) == (False, "late")


def test_a_close_waits_for_an_event_on_its_way_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    closing = threading.Thread(target=opened.close)
    opened.start(QUIET)
    [session_child] = run.session_children
    emit = session_child.emit

    def halfway(event: Event) -> None:
        closing.start()
        closing.join(1)
        assert (closing.is_alive(), opened[0].wait(0)) == (True, None)
        emit(event)

    monkeypatch.setattr(session_child, "emit", halfway)
    session_child.heard("linked")
    closing.join()
    assert opened.heard() == SessionLinked(ASKED)


def test_an_event_or_a_voice_order_overtaken_by_a_close_ends_quietly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    opened.start(QUIET)
    [overtaken] = run.session_children
    close_first = MagicMock()
    close_first.__enter__.side_effect = opened.close
    monkeypatch.setattr(overtaken, "emitting", close_first)
    overtaken.heard("linked")
    run.session_children.append(overtaken)
    run.set_session_voice(SetSessionVoice(True), opened.events.put)
    assert opened.events.empty()


def test_a_child_that_does_not_open_or_is_gone_at_once_ends_the_session_as_crashed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    opened.start("pass")
    assert opened.heard() == SessionEnded(ASKED, "crashed")
    monkeypatch.setattr(run, "open_child", MagicMock(side_effect=OSError))
    with pytest.raises(OSError):
        opened.ask()
    run.set_session_voice(SetSessionVoice(True), opened.events.put)
    assert opened.heard() == SessionEnded(ASKED, "crashed")
    assert opened.events.empty()


def test_a_child_that_quits_crashes_once_and_what_it_spills_stays_out_of_the_log(
    monkeypatch: pytest.MonkeyPatch,
    recorded: Told,
    capsys: pytest.CaptureFixture[str],
) -> None:
    opened = Opened(monkeypatch)
    unsent = MagicMock(wraps=SimpleQueue[str | None]())
    monkeypatch.setattr(run, "SimpleQueue", {str | None: lambda: unsent})
    before = set(threading.enumerate())
    quits = opened.start(SPILLS)
    started = set(threading.enumerate()) - before
    assert opened.heard() == SessionEnded(ASKED, "crashed")
    assert quits.wait(10) == 0
    monkeypatch.setattr(quits, "close", closed := MagicMock())
    run.set_session_voice(SetSessionVoice(True), opened.events.put)
    opened.close()
    for each in started:
        each.join(10)
    assert all(each.daemon for each in started)
    assert (closed.mock_calls, opened.events.empty()) == ([call()], True)
    assert unsent.get.mock_calls == [call()] * 2
    assert capsys.readouterr().err == "session: unknown line\n" * 3
    [fault] = recorded
    assert (fault["process"], fault["where"]) == ("session", "Link")
