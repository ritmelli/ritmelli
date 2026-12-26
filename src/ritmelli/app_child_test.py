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
from ritmelli.diagnostics import calls
from ritmelli.machine.installed import MIC_MODE, UPDATE_MODE
from ritmelli.ports.process.child import app_argv, open_child
from ritmelli.reports.allowlist_test import SECRETS

WAIT_S = 15


def fails(_: Sequence[str]) -> int:
    raise RuntimeError(*SECRETS)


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
    for where in ("source", "voice-changer", "session", "analyze"):
        monkeypatch.setitem(app.MODES, f"--{where}", fails)
        assert app.main([f"--{where}", "x"]) == 70
        line = capsys.readouterr().err
        told = fault_of(line)
        assert (told["where"], told["opens"]) == (where, True)
        assert told["fault"]["frames"][-1] == raised
        assert not [secret for secret in SECRETS if secret in line]
    assert stacks == ["on"] * 4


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
    for name in ("--run", "--link", "--mock", "--describe", "--contract"):
        monkeypatch.setitem(app.MODES, name, fails)
        with pytest.raises(RuntimeError, match=SECRETS[0]):
            app.main([name])


def test_an_action_the_mic_setup_does_not_know_still_exits_with_2() -> None:
    with pytest.raises(SystemExit) as ended:
        app.main([MIC_MODE, "nada"])
    assert ended.value.code == 2


def test_a_child_with_no_stderr_runs_all_the_same(
    stacks: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setitem(app.MODES, "--analyze", len)
    assert (app.main(["--analyze", "x", "y", "z"]), stacks) == (3, [])


@pytest.mark.usefixtures("recorded")
@pytest.mark.timeout(2 * WAIT_S)
def test_the_source_child_names_the_line_of_a_request_that_failed_and_of_a_broken_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYTHONPATH", str(Path(ritmelli.__file__).parents[1]))
    told = SimpleQueue[calls.Record]()
    calls.record_with(told.put)
    source = open_child(app_argv("--source", "youtube"), print, print, None)
    source.send(json.dumps({"id": 1, "op": "resolve", "target": SECRETS[0]}))
    source.send("x")
    code = source.wait(WAIT_S)
    source.kill()
    records = [told.get(timeout=WAIT_S) for _ in range(3)]
    failed, broken = [each for each in records if each["kind"] == "fault"]
    [ended] = [each for each in records if each["kind"] == "child"]
    assert {each["process"] for each in records} == {"source"}
    assert (ended["opens"], ended["numbers"]["exit"]) == (True, 70)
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
