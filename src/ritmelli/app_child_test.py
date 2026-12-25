import json
import sys
from collections.abc import Sequence
from pathlib import Path
from queue import SimpleQueue
from typing import Any

import pytest

import ritmelli
from ritmelli import app
from ritmelli.app_modes_test import stacks as stacks
from ritmelli.machine.installed import MIC_MODE, UPDATE_MODE
from ritmelli.ports.process.child import app_argv, open_child
from ritmelli.reports.allowlist_test import SECRETS

WAIT_S = 15


def fails(_: Sequence[str]) -> int:
    raise ValueError(*SECRETS)


def fault_of(line: str) -> dict[str, Any]:
    kind, _, record = line.partition(" ")
    assert kind == "fault"
    return json.loads(record)


def test_a_child_that_raises_names_the_line_with_no_text_and_exits_with_70(
    stacks: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    raised = {
        "file": "app_child_test.py",
        "function": "fails",
        "line": fails.__code__.co_firstlineno + 1,
        "ours": True,
    }
    for where in ("source", "voice-changer", "analyze"):
        monkeypatch.setitem(app.MODES, f"--{where}", fails)
        assert app.main([f"--{where}", "x"]) == 70
        line = capsys.readouterr().err
        told = fault_of(line)
        assert (told["where"], told["opens"]) == (where, True)
        assert told["fault"]["frames"][-1] == raised
        assert not [secret for secret in SECRETS if secret in line]
    assert stacks == ["on"] * 3


def test_a_system_mode_that_raises_exits_with_70_and_writes_nothing(
    stacks: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name in (UPDATE_MODE, MIC_MODE):
        monkeypatch.setitem(app.MODES, name, fails)
        assert app.main([name]) == 70
    assert (capsys.readouterr(), stacks) == (("", ""), [])


def test_a_mode_that_a_person_opens_still_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("--run", "--mock", "--describe", "--contract"):
        monkeypatch.setitem(app.MODES, name, fails)
        with pytest.raises(ValueError, match=SECRETS[0]):
            app.main([name])


def test_a_source_that_does_not_exist_exits_with_2_and_says_so(
    stacks: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert app.main(["--source", "nada"]) == 2
    assert capsys.readouterr().err == "no source named nada\n"


def test_a_child_with_no_stderr_runs_all_the_same(
    stacks: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setitem(app.MODES, "--analyze", len)
    assert (app.main(["--analyze", "x", "y", "z"]), stacks) == (3, [])


@pytest.mark.timeout(2 * WAIT_S)
def test_the_source_child_names_the_line_of_a_request_that_failed_and_of_a_broken_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYTHONPATH", str(Path(ritmelli.__file__).parents[1]))
    said = SimpleQueue[str]()
    source = open_child(app_argv("--source", "youtube"), print, said.put, None)
    source.send(json.dumps({"id": 1, "op": "resolve", "target": SECRETS[0]}))
    source.send("x")
    code = source.wait(WAIT_S)
    source.kill()
    failed, broken = [fault_of(said.get(timeout=WAIT_S)) for _ in range(2)]
    refused = failed["fault"]["frames"][-1]["file"]
    assert (failed["where"], failed["opens"], refused) == (
        "resolve",
        False,
        "sources/youtube/ids.py",
    )
    ours = [each["file"] for each in broken["fault"]["frames"] if each["ours"]]
    assert (code, broken["where"], broken["fault"]["type"], ours[-1]) == (
        70,
        "source",
        "JSONDecodeError",
        "sources/child.py",
    )
