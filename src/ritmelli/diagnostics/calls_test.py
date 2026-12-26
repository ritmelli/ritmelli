import io
import json
import re
import runpy
from http.client import IncompleteRead
from typing import Any

import numpy as np
import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import calls

type Told = list[calls.Record]


def came(process: str, where: str, error: str, *lines: tuple[str, int]) -> calls.Record:
    frames = [{"file": file, "line": line} for file, line in lines]
    told = {"type": error, "frames": frames}
    return {"process": process, "where": where, "fault": told}


def test_no_destination_tells_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    told = diagnostics.described(ValueError(), "load")
    assert [diagnostics.kept(told), diagnostics.kept(told)] == [True, True]
    diagnostics.reason("deck.late")
    calls.tell_later(dict)
    runpy.run_path(calls.__file__)["tell_later"](dict)
    assert capsys.readouterr() == ("", "")


def test_each_call_tells_one_record_with_its_time_and_no_text(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(calls.time, "monotonic", lambda: calls.BEGAN + 1.23456)
    diagnostics.fault(OSError("Nome Secreto", "busca secreta"), "skip")
    diagnostics.reason("deck.late", seconds=1.5)
    diagnostics.health("deck.stuck", opens=True, seconds=1.5)
    for told in recorded:
        assert (told.pop("process"), told.pop("up")) == ("app", 1.235)
        assert re.fullmatch(r"\d{4}(-\d\d){2}T(\d\d:){2}\d\d\.\d{3}Z", told.pop("at"))
    numbers = {"seconds": 1.5}
    error: calls.Record = {"type": "OSError", "frames": [], "causes": [], "numbers": {}}
    assert recorded == [
        {"kind": "fault", "opens": True, "where": "skip", "fault": error},
        {"kind": "reason", "opens": False, "code": "deck.late", "numbers": numbers},
        {"kind": "health", "opens": True, "code": "deck.stuck", "numbers": numbers},
    ]


def test_a_known_failure_opens_no_report(recorded: Told) -> None:
    refused = type("Refused", (Exception,), {"expected": True})()
    diagnostics.fault(refused, "load")
    diagnostics.fault(OSError(), "load", expected=True)
    diagnostics.fault(ConnectionResetError(), "asyncio")
    diagnostics.fault(IncompleteRead(b"", 97), "load")
    diagnostics.health("deck.stuck", opens=False)
    assert [told["opens"] for told in recorded] == [False, False, False, True, False]


def test_a_place_that_keeps_failing_is_told_once_in_a_while_with_how_many_it_left_out(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [0.0]
    monkeypatch.setattr(calls.time, "monotonic", lambda: clock[0])
    for second in range(180):
        clock[0] = float(second)
        diagnostics.fault(ValueError(), "watch")
    with_more = diagnostics.described(ValueError(), "watch") | {"more": 5}
    diagnostics.kept(with_more)
    clock[0] = 180.0
    diagnostics.kept(with_more)
    assert [told.get("more") for told in recorded] == [None, 59, 59, 70]


def test_only_the_same_failure_at_the_same_line_is_left_out(recorded: Told) -> None:
    apart = [
        came("app", "lap", "OSError", ("b.py", 2)),
        came("source", "lap", "OSError", ("b.py", 2)),
        came("app", "skip", "OSError", ("b.py", 2)),
        came("app", "lap", "TypeError", ("b.py", 2)),
        came("app", "lap", "OSError", ("c.py", 2)),
        came("app", "lap", "OSError", ("b.py", 3)),
    ]
    assert all(diagnostics.kept(a) and a.items() <= recorded[-1].items() for a in apart)
    assert not diagnostics.kept(came("app", "lap", "OSError", ("a.py", 1), ("b.py", 2)))


def test_a_child_tells_each_record_in_a_line_of_its_stderr_while_it_is_open(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    stderr = io.StringIO()
    monkeypatch.setattr("sys.stderr", stderr)
    diagnostics.fault(ValueError(), "load")
    diagnostics.to_stderr()
    diagnostics.fault(ValueError(), "load")
    measured: Any = np.float32(0.5)
    diagnostics.reason("deck.late", seconds=measured)
    [fault, reason] = [line.partition(" ") for line in stderr.getvalue().splitlines()]
    assert (fault[0], json.loads(fault[2])["where"]) == ("fault", "load")
    assert (reason[0], json.loads(reason[2])["numbers"]) == ("reason", {"seconds": 0.5})
    stderr.close()
    diagnostics.reason("deck.late", seconds=1.5)
