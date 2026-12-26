from collections.abc import Iterable, Sequence
from itertools import count
from types import SimpleNamespace
from typing import Any

import pytest

from ritmelli.machine import tasks

MIC = tasks.MIC_TASK
STATUS = ("WindowsPowerShell\\v1.0\\powershell.exe", "-NoProfile", "-Command")
FIELDS = (
    "$($task.State)",
    "$($info.LastRunTime.Ticks)",
    "$($info.LastTaskResult)",
)
MISSING = "Get-ScheduledTask : No MSFT_ScheduledTask objects found.\r\n"


class Pc:
    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        statuses: Iterable[str | int | TimeoutError],
        run_code: int,
        clock: Iterable[float],
    ) -> None:
        self.log: list[tuple[object, ...]] = []
        self.reads: list[str] = []
        self.statuses, self.run_code = iter(statuses), run_code
        now = iter(clock).__next__
        monkeypatch.setattr(tasks, "system32", str)
        monkeypatch.setattr(tasks, "run", self.run)
        monkeypatch.setattr(
            tasks, "time", SimpleNamespace(monotonic=now, sleep=self.sleep)
        )

    def sleep(self, seconds: float) -> None:
        self.log.append(("sleep", seconds))

    def run(self, argv: Sequence[str], timeout: float) -> tuple[int, str]:
        if argv[1] == "/run":
            self.log.append((*argv, timeout))
            return self.run_code, "ERROR: Access is denied.\r\n"
        self.log.append((*argv[:3], timeout))
        self.reads.append(argv[3])
        status = next(self.statuses)
        if isinstance(status, TimeoutError):
            raise status
        if isinstance(status, int):
            cmdlets = argv[3].split(";")[:2]
            stops = all("-ErrorAction Stop" in cmdlet for cmdlet in cmdlets)
            return status if stops else 0, MISSING
        shown = argv[3].split('"')[1]
        for field, value in zip(FIELDS, status.split("|"), strict=True):
            shown = shown.replace(field, value)
        return 0, f"{shown}\r\n"


def test_a_run_waits_for_the_task_to_start_and_then_to_end(
    monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    refused = "Running|6|2147946720"
    statuses = ["Ready|5|1", "Ready|5|1", "Ready|6|267009", refused, "Ready|6|0"]
    pc = Pc(monkeypatch, statuses, 0, count())
    assert tasks.run_to_end(MIC) is None
    assert "-TaskPath '\\Ritmelli\\' -TaskName 'Microfone'" in pc.reads[0]
    assert pc.log == [
        (*STATUS, 30.0),
        ("schtasks.exe", "/run", "/tn", MIC, 30.0),
        (*STATUS, 91),
        ("sleep", 0.5),
        (*STATUS, 89),
        ("sleep", 0.5),
        (*STATUS, 87),
        ("sleep", 0.5),
        (*STATUS, 85),
    ]
    assert recorded == []


def test_a_task_that_failed_leaves_its_exit_code(
    monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    Pc(monkeypatch, ["Ready|5|0", "Ready|6|70"], 0, count())
    assert tasks.run_to_end(MIC) is None
    assert [(told["kind"], told["code"], told["numbers"]) for told in recorded] == [
        ("reason", "mic_setup.task_failed", {"exit": 70})
    ]


@pytest.mark.parametrize(
    ("statuses", "run_code", "error"),
    [
        ([1], 0, f"the task {MIC} can't be read (1): {MISSING.strip()}"),
        (["Ready|5|0"], 1, "schtasks /run failed (1): ERROR: Access is denied."),
    ],
)
def test_a_task_that_cannot_run_says_why(
    monkeypatch: pytest.MonkeyPatch,
    statuses: list[str | int],
    run_code: int,
    error: str,
) -> None:
    Pc(monkeypatch, statuses, run_code, count())
    assert tasks.run_to_end(MIC) == error


@pytest.mark.parametrize(
    ("late", "slept"),
    [
        ("Running|6|267009", [("sleep", 0.25)]),
        (TimeoutError("powershell.exe ran past"), []),
    ],
)
def test_a_task_still_running_at_the_deadline_gets_only_the_time_left(
    monkeypatch: pytest.MonkeyPatch,
    late: str | TimeoutError,
    slept: list[tuple[object, ...]],
) -> None:
    pc = Pc(monkeypatch, ["Ready|5|0", late], 0, [0.0, 91.0, 91.75, 92.0])
    assert tasks.run_to_end(MIC) == "the task ran past 92 s"
    assert pc.log[2:] == [(*STATUS, 1.0), *slept]
