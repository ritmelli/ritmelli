import sys
import threading
import time

import pytest

from ritmelli.kernel import Event
from ritmelli.machine.installed import MIC_TASK
from ritmelli.ports.sound_device import run, start
from ritmelli.ports.sound_device.effects import (
    DevicesFailed,
    DevicesOpened,
    MicChecked,
    MicSetupEnded,
    OpenDevices,
    RunMicSetup,
)
from ritmelli.ports.sound_device.reopen_test import closing, logged, started
from ritmelli.ports.sound_device.start_test import UMC

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows audio devices")


@pytest.mark.parametrize(("target", "filtered"), [(456, True), (0, False)])
def test_open_devices_reopens_the_names_asked_and_tells_the_names_that_opened(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    capsys: pytest.CaptureFixture[str],
    target: int,
    filtered: bool,
) -> None:
    log = logged(monkeypatch)
    started(
        monkeypatch, request, log, [closing(log, 1), closing(log, 2)], [123, target]
    )
    capsys.readouterr()
    asked, told = OpenDevices("default", "Out 2"), list[Event]()
    run.open_devices(asked, told.append)
    assert told == [DevicesOpened(asked, UMC, None), MicChecked(UMC, filtered)]
    said = capsys.readouterr().out
    assert said == f"microphone '{UMC}': filter ready: {filtered}\n"
    assert "open default Out 2" in log


def test_devices_that_do_not_open_are_told_with_the_cause(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    log = logged(monkeypatch)
    error = OSError("Error opening InputStream: Unanticipated host error")
    started(monkeypatch, request, log, [closing(log, 1), error], [123])
    asked, told = OpenDevices("In 9", None), list[Event]()
    run.open_devices(asked, told.append)
    assert told == [DevicesFailed(asked, str(error))]


def test_the_mic_setup_runs_the_mic_task_on_a_thread_that_a_close_does_not_wait_for(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    release, ran = threading.Event(), list[tuple[str, bool]]()

    def run_to_end(name: str) -> str:
        ran.append((name, start.one_mic_setup.locked()))
        release.wait(5)
        return "the task ran past 92 s"

    monkeypatch.setattr(run, "run_to_end", run_to_end)
    before, asked, told = set(threading.enumerate()), RunMicSetup(UMC), list[Event]()
    run.run_mic_setup(asked, told.append)
    (task,) = set(threading.enumerate()) - before
    assert task.daemon and told == []
    release.set()
    task.join(5)
    assert ran == [(MIC_TASK, True)]
    assert told == [MicSetupEnded(asked, "the task ran past 92 s")]
    assert capsys.readouterr().out == "mic setup: 'the task ran past 92 s'\n"


def test_two_mic_setups_run_the_task_one_after_the_other(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    inside, most = [0], [0]

    def run_to_end(name: str) -> None:
        inside[0] += 1
        most[0] = max(most[0], inside[0])
        time.sleep(0.1)
        inside[0] -= 1

    monkeypatch.setattr(run, "run_to_end", run_to_end)
    before, told = set(threading.enumerate()), list[Event]()
    for mic in ("In 1", "In 2"):
        run.run_mic_setup(RunMicSetup(mic), told.append)
    for thread in set(threading.enumerate()) - before:
        thread.join(5)
    assert (most, len(told), capsys.readouterr().out) == ([1], 2, "")
