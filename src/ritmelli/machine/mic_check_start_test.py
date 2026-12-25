import json
import sys
from typing import Any, NoReturn

import pytest

from ritmelli.diagnostics.calls import Record
from ritmelli.machine import mic_check
from ritmelli.machine.mic_check_test import MIC, UMC_IN, UMC_OUT, Sd
from ritmelli.machine.mic_check_test import plug as plug
from ritmelli.machine.mic_slots_test import Registry
from ritmelli.reports.allowlist_test import SECRETS


def functions(fault: Record) -> list[str]:
    return [frame["function"] for frame in fault["fault"]["frames"]]


def test_the_silent_devices_recorded_are_read_back_and_none_without_a_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mic_check, "winreg", Registry(), raising=False)
    before = mic_check.recorded()
    mic_check.record([UMC_IN, UMC_OUT])
    assert (before, mic_check.recorded()) == ([], [UMC_IN, UMC_OUT])


def test_a_check_by_name_opens_only_the_devices_named(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found = Sd((UMC_IN, 2, 0, "gives"), (MIC, 2, 0, "gives"))
    monkeypatch.setitem(sys.modules, "sounddevice", found)
    checked = {"checked": [UMC_IN], "silent": [], "failed": []}
    assert mic_check.run([UMC_IN]) == checked


def test_the_first_devices_that_do_not_open_leave_their_error_and_no_name(
    plug: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = [f"Microfone Secreto (USB) {n}" for n in range(6)]
    sd = plug(*((name, 2, 0, "gives") for name in names))

    def refuse(device: int, **_: object) -> NoReturn:
        raise type(f"Refused{device}", (Exception,), {})(" ".join(SECRETS))

    monkeypatch.setattr(sd, "RawInputStream", refuse)
    report = mic_check.after_restart()
    assert report.summary == f"devices: 0 checked; couldn't open: {'; '.join(names)}"
    for number, fault in enumerate(report.faults):
        assert (fault["where"], fault["opens"]) == ("mic_check", False)
        assert fault["fault"]["type"] == f"Refused{number}"
        assert functions(fault) == ["_listen", "refuse"]
    assert len(report.faults) == 5
    kept = json.dumps(report.faults, ensure_ascii=False)
    assert not [secret for secret in SECRETS if secret in kept]


def test_a_check_that_broke_leaves_its_line(
    plug: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> NoReturn:
        raise RuntimeError("Error querying device -1")

    monkeypatch.setattr(plug(), "query_devices", broken)
    [fault] = mic_check.after_restart().faults
    assert (fault["where"], fault["opens"]) == ("mic_check", True)
    assert functions(fault) == ["check", "run", "broken"]
