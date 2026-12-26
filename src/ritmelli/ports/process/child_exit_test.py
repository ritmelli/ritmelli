import json
import os
import signal
import sys
import threading
from collections.abc import Callable
from queue import SimpleQueue
from typing import Any
from unittest import mock

import pytest

from ritmelli.diagnostics.outside_test import PAGE_FAULT
from ritmelli.ports.process import child as process
from ritmelli.ports.process.child import Cause, Child, broke, open_child
from ritmelli.reports.allowlist_test import SECRETS

Told = list[dict[str, Any]]
WINDOWS = sys.platform == "win32"
CRASH = 0xC0000005 if WINDOWS else signal.SIGSEGV
CRASHED = 0xC0000005 if WINDOWS else -11
KILLED = 1 if WINDOWS else -9
PYTHON = getattr(sys, "_base_executable", sys.executable)
EXITS = "import sys; sys.exit(int(sys.stdin.readline() or 0))"
WORKS_ON = "import sys, time; sys.stdin.read(); time.sleep(9)"
SHUTS = "import os, time; os.close(1); time.sleep(9)"
SAYS = "import sys; sys.stderr.write(sys.argv[2])"
OF_FFMPEG = {
    "kind": "child",
    "opens": False,
    "process": "ffmpeg",
    "numbers": {"exit": 1, "measures_duration": 1},
}


def lived(
    argv: list[str],
    act: Callable[[Child], None],
    heard: Callable[[str | None], None] = lambda _: None,
    said: Callable[[str], None] = lambda _: None,
    timeout: float | None = None,
) -> Child:
    """A child after act ran on it and each thread that follows it ended."""
    before = set(threading.enumerate())
    child = open_child([PYTHON, "-c", *argv], heard, said, timeout)
    followers = set(threading.enumerate()) - before
    act(child)
    for each in followers:
        each.join(5)
    return child


@pytest.mark.timeout(10)
def test_a_child_that_crashes_is_told_with_its_code_and_nothing_it_was_given(
    recorded: Told,
) -> None:
    def crash(child: Child) -> None:
        child.close()
        os.kill(child.pid, CRASH)

    modes = {
        "--source": "source",
        "--analyze": "analysis",
        "--voice-changer": "voice_changer",
    }
    for mode, name in modes.items():
        child = lived([WORKS_ON, mode, *SECRETS], crash)
        told = recorded.pop()
        del told["at"], told["up"], told["numbers"]["seconds"]
        assert told == {
            "kind": "child",
            "opens": True,
            "process": name,
            "numbers": {"exit": CRASHED, "pid": child.pid},
        }
    assert recorded == []
    codes = (-11, -1, 0, 1, 69, 70, 71, 0xBFFFFFFF, 0xC0000000, 0xC0000005)
    assert [*filter(broke, codes)] == [-11, -1, 70, 0xC0000000, 0xC0000005]


@pytest.mark.timeout(10)
def test_a_child_that_the_app_killed_or_that_exits_with_0_is_not_told(
    recorded: Told,
) -> None:
    lived([EXITS, "--source"], Child.kill)
    lived([EXITS, "--source"], Child.close)
    lived([EXITS, "--other"], lambda child: child.send("70"))
    assert recorded == []


@pytest.mark.timeout(10)
def test_a_child_past_its_time_limit_is_told_as_late_with_the_seconds_it_lived(
    recorded: Told,
) -> None:
    lived([EXITS, "--source"], lambda _: None, timeout=0.5)
    [told] = recorded
    numbers = told["numbers"]
    assert (told["opens"], numbers["exit"], numbers["late"]) == (False, KILLED, 1)
    assert 0.4 < numbers["seconds"] < 5


@pytest.mark.timeout(10)
def test_the_first_cause_is_the_one_told_and_a_time_limit_opens_no_report(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(process, "terminate", mock.Mock())

    def ended(cause: Cause, code: int) -> tuple[bool, dict[str, float]]:
        def act(child: Child) -> None:
            child.kill(cause)
            child.kill()
            child.send(str(code))

        lived([EXITS, "--source"], act)
        told = recorded.pop()
        del told["numbers"]["pid"], told["numbers"]["seconds"]
        return told["opens"], told["numbers"]

    assert ended("late", 70) == (False, {"exit": 70, "late": 1})
    assert ended("frozen", 70) == (False, {"exit": 70, "frozen": 1})
    assert ended("gone", 70) == (True, {"exit": 70})
    assert ended("gone", 3) == (False, {"exit": 3})


@pytest.mark.timeout(10)
def test_a_kill_from_who_hears_the_end_of_the_output_does_not_hide_that_end(
    recorded: Told,
) -> None:
    opened = SimpleQueue[Child]()

    def heard(line: str | None) -> None:
        assert line is None
        opened.get(timeout=1).kill()

    child = lived([SHUTS, "--source"], opened.put, heard)
    [told] = recorded
    del told["numbers"]["seconds"]
    assert told["numbers"] == {"exit": KILLED, "pid": child.pid}


@pytest.mark.timeout(10)
def test_a_record_in_the_stderr_of_a_child_is_told_and_any_other_line_is_said(
    recorded: Told,
) -> None:
    whole = f"fault {json.dumps(PAGE_FAULT)}"
    lines = [whole, f"child {json.dumps(OF_FFMPEG)}", whole[:-1], *SECRETS]
    said = list[str]()
    lived([SAYS, "--analyze", "\n".join(lines)], lambda _: None, said=said.append)
    assert said == lines[2:]
    assert [told["process"] for told in recorded] == ["analysis", "ffmpeg"]
    said.clear()
    lived([SAYS, "--other", "\n".join(lines)], lambda _: None, said=said.append)
    assert (said, len(recorded)) == (lines, 2)
