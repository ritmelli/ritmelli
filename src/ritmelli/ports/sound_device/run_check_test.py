import json
import sys
import threading
from collections.abc import Sequence
from itertools import count
from types import SimpleNamespace

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel import Event
from ritmelli.machine.installed import MIC_MODE
from ritmelli.ports.sound_device import run
from ritmelli.ports.sound_device.effects import CheckDevices, DevicesChecked
from ritmelli.reports.allowlist_test import SECRETS

UMC = "BEHRINGER UMC 404HD 192k"
UMC_IN = f"IN 1-2 ({UMC})"
UMC_OUT = f"OUT 1-2 ({UMC})"
START = CheckDevices(only_recorded=True)
AFTER_SETUP = CheckDevices(only_recorded=False)
LASTED = 3


class Apart:
    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        out: str | None,
        code: int = 0,
        failure: type[OSError] = TimeoutError,
    ) -> None:
        self.argv: list[str] = []
        self.out = out
        self.code = code
        self.failure = failure
        self.release = threading.Event()
        clock = SimpleNamespace(monotonic=count(10, LASTED).__next__)
        monkeypatch.setattr(run, "time", clock)
        monkeypatch.setattr(run, "run", self.run)

    def run(self, argv: Sequence[str], timeout: float) -> tuple[int, str]:
        self.argv = [*argv]
        self.release.wait(5)
        if self.out is None:
            raise self.failure(f"ran past {timeout} s")
        return self.code, self.out


def checked(apart: Apart, effect: CheckDevices) -> list[Event]:
    before, told = set(threading.enumerate()), list[Event]()
    run.check_devices(effect, told.append)
    (thread,) = set(threading.enumerate()) - before
    assert thread.daemon and told == []
    apart.release.set()
    thread.join(5)
    return told


def ends(recorded: Told) -> list[tuple[bool, dict[str, float]]]:
    """The opens of each check since the last call, and its numbers but seconds."""
    found: list[tuple[bool, dict[str, float]]] = []
    for each in recorded:
        assert each.keys() == {"at", "up", "kind", "process", "opens", "numbers"}
        assert (each["kind"], each["process"]) == ("child", "mic_check")
        assert each["numbers"].pop("seconds") == LASTED
        found.append((each["opens"], each["numbers"]))
    recorded.clear()
    return found


def test_the_start_checks_apart_only_the_recorded_silent_devices(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(run, "recorded", lambda: [UMC_IN, UMC_OUT])
    found = {"checked": [UMC_IN, UMC_OUT], "silent": [UMC_IN, UMC_OUT], "failed": []}
    apart = Apart(monkeypatch, f"a line of PortAudio\n{json.dumps(found)}\n")
    told = checked(apart, START)
    named = [f"--aparelho={UMC_IN}", f"--aparelho={UMC_OUT}"]
    module = [sys.executable, "-m", "ritmelli.app"]
    assert apart.argv == [*module, MIC_MODE, "confere", *named]
    assert told == [DevicesChecked(START, (UMC,))]
    said = f"devices: 2 recorded silent\ndevices: silent: '{UMC}'\n"
    assert capsys.readouterr().out == said


def test_with_no_silent_device_recorded_the_start_checks_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(run, "recorded", list)
    before, told = set(threading.enumerate()), list[Event]()
    run.check_devices(START, told.append)
    assert (set(threading.enumerate()) - before, told) == (set(), [])
    assert capsys.readouterr().out == "devices: 0 recorded silent\n"


def test_after_the_mic_setup_the_exe_checks_every_device(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(run, "recorded", lambda: [UMC_IN])
    found = {"checked": [UMC_IN, UMC_OUT], "silent": [], "failed": []}
    apart = Apart(monkeypatch, json.dumps(found))
    told = checked(apart, AFTER_SETUP)
    assert apart.argv == [sys.executable, MIC_MODE, "confere"]
    assert (told, capsys.readouterr().out) == ([DevicesChecked(AFTER_SETUP, ())], "")


def test_a_check_that_fails_warns_nothing_and_says_why(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    recorded: Told,
) -> None:
    told = checked(Apart(monkeypatch, None), AFTER_SETUP)
    said = "devices: not checked (TimeoutError('ran past 30.0 s'))\n"
    assert (told, capsys.readouterr().out) == ([], said)
    assert ends(recorded) == [(False, {"late": 1})]
    checked(Apart(monkeypatch, None, failure=PermissionError), AFTER_SETUP)
    assert [(each["kind"], each["where"]) for each in recorded] == [
        ("fault", "check_devices")
    ]


def test_a_check_whose_process_ends_badly_tells_its_exit_code_and_opens_one_report(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    monkeypatch.setattr(run, "recorded", lambda: SECRETS)
    assert checked(Apart(monkeypatch, "\n".join(SECRETS), 70), START) == []
    assert ends(recorded) == [(True, {"exit": 70})]
    assert checked(Apart(monkeypatch, "\n".join(SECRETS), 1), START) == []
    line = recorded.pop()
    assert (line["where"], line["opens"]) == ("check_devices", True)
    assert ends(recorded) == [(False, {"exit": 1})]
    told = checked(Apart(monkeypatch, '{"silent": []}', 0xC0000005), START)
    assert told == [DevicesChecked(START, ())]
    assert ends(recorded) == [(True, {"exit": 0xC0000005})]
