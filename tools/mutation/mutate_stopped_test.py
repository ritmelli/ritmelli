import multiprocessing
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import mutate
import pytest

PYTEST_INI = Path(__file__).parents[2] / "pytest.ini"
KINDS = (
    '[[kind]]\nname = "catalog"\n'
    'paths = ["planted/*/**", "src/ritmelli/audio/effects.py"]\n'
    '[[kind]]\nname = "sound"\npaths = ["src/ritmelli/audio/**"]\n'
)
CATALOG_TEST = "src/ritmelli/features/catalog_test.py"
PATHS = (
    "src/ritmelli/audio/effects.py",
    "planted/a/planted.py",
    "src/ritmelli/audio/device.py",
)
SAME = "def same(a, b):\n    for equal in [a == b]:\n        return int(equal)\n"
VALUES = "A = 1\nB = 1\nC = 1\n"
CHANGES = {
    "pass\nB = 1\nC = 1\n": "values.py:1: <module>: A = 1 -> pass",
    "A = 2\nB = 1\nC = 1\n": "values.py:1: <module>: 1 -> 2",
    "A = 1\npass\nC = 1\n": "values.py:2: <module>: B = 1 -> pass",
    "A = 1\nB = 2\nC = 1\n": "values.py:2: <module>: 1 -> 2",
    "A = 1\nB = 1\npass\n": "values.py:3: <module>: C = 1 -> pass",
    "A = 1\nB = 1\nC = 2\n": "values.py:3: <module>: 1 -> 2",
}
FIRST, SECOND, *_ = CHANGES.values()
OUT_OF_TIME = (
    b"Failed: Timeout (>10.0s) from pytest-timeout.",
    b"++++++++++ Timeout ++++++++++",
    b"the tests ran past 120 s\n",
)


class Pytest:
    """A pytest that plays what the scenario says for the change in its copy."""

    def __init__(self, play: Callable[["Pytest"], bytes], root: Path) -> None:
        self.play = play
        self.case = case(root)
        self.returncode = 0
        self.killed = threading.Event()

    def __enter__(self) -> "Pytest":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def communicate(self, timeout: float) -> tuple[bytes, None]:
        output = self.play(self)
        self.returncode = len(output)
        return output, None

    def kill(self) -> None:
        self.killed.set()


def case(root: Path) -> int:
    return [VALUES, *CHANGES].index((root / "values.py").read_text("utf-8"))


def plant(root: Path, monkeypatch: pytest.MonkeyPatch, cores: int) -> None:
    root.mkdir(exist_ok=True)
    (root / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (root / "kinds.toml").write_text(KINDS, "utf-8")
    (root / "values.py").write_text(VALUES, "utf-8")
    (root / "values_test.py").write_text("", "utf-8")
    monkeypatch.setattr(multiprocessing, "cpu_count", lambda: cores)


def test_a_survivor_shows_before_a_run_stopped_at_the_next_mutant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (tmp_path / "kinds.toml").write_text(KINDS, "utf-8")
    (tmp_path / "same.py").write_text(SAME, "utf-8")

    def failure(root: Path, tests: list[Path]) -> None:
        if "pass" in (root / "same.py").read_text("utf-8"):
            raise TimeoutError

    monkeypatch.setattr(mutate, "failure", failure)
    shown = tmp_path / "shown"
    with shown.open("w", encoding="utf-8") as out:
        monkeypatch.setattr(sys, "stdout", out)
        with pytest.raises(TimeoutError):
            mutate.survivors(tmp_path, "same.py", {2, 3}, set())
        assert shown.read_text("utf-8") == "same.py:2: same: a == b -> a != b\n"


def test_a_file_the_catalog_kind_covers_runs_the_catalog_tests_and_another_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (tmp_path / "kinds.toml").write_text(KINDS, "utf-8")
    for path in (*PATHS, CATALOG_TEST):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("X = 1\n", "utf-8")
    ran: list[list[Path]] = []

    def failure(root: Path, tests: list[Path]) -> None:
        ran.append(tests)

    monkeypatch.setattr(mutate, "failure", failure)
    for path in PATHS:
        mutate.survivors(tmp_path, path, set(), set())
    catalog = [tmp_path / CATALOG_TEST]
    assert ran == [catalog, catalog, []]


def test_survivors_show_in_order_each_once_those_before_it_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plant(tmp_path, monkeypatch, 3)
    second_ended, two_shown = threading.Event(), threading.Event()
    lines: list[str] = []

    def failure(root: Path, tests: list[Path]) -> None:
        if case(root) == 1:
            second_ended.wait(5)
        if case(root) == 2:
            second_ended.set()
        if case(root) == 3:
            assert two_shown.wait(5)

    def shown(line: str) -> str:
        lines.append(line)
        if lines == [FIRST, SECOND]:
            two_shown.set()
        return line

    monkeypatch.setattr(mutate, "failure", failure)
    monkeypatch.setattr(mutate, "shown", shown)
    found = mutate.survivors(tmp_path, "values.py", {1, 2, 3}, set())
    assert found == lines == [*CHANGES.values()]


def test_a_case_out_of_time_beside_others_runs_again_with_nothing_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plant(tmp_path, monkeypatch, 2)
    second, again = threading.Event(), threading.Event()
    ran: list[int] = []
    beside: list[int] = []

    def failure(root: Path, tests: list[Path]) -> bytes | None:
        ran.append(case(root))
        if case(root) == 1 and ran.count(1) == 1:
            second.wait(5)
            return OUT_OF_TIME[0]
        if case(root) == 1:
            again.set()
        if case(root) > 1:
            second.set()
            beside.extend([case(root)] if again.wait(0.1) else [])
        return b"caught" if case(root) > 1 else None

    monkeypatch.setattr(mutate, "failure", failure)
    assert mutate.survivors(tmp_path, "values.py", {1, 2}, set()) == [FIRST]
    assert (sorted(ran), beside) == ([0, 0, 1, 1, 2, 3, 4], [])


def test_each_time_limit_is_told_from_a_failure_and_counts_for_a_case_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[int] = []

    def survivors(cores: int, output: bytes) -> list[str]:
        def failure(root: Path, tests: list[Path]) -> bytes | None:
            ran.append(case(root))
            limited = case(root) == 1 or (case(root) == 2 and ran.count(2) == 1)
            return output if limited else None

        ran.clear()
        monkeypatch.setattr(mutate, "failure", failure)
        root = tmp_path / f"{cores}{OUT_OF_TIME.index(output)}"
        plant(root, monkeypatch, cores)
        return mutate.survivors(root, "values.py", {1}, set())

    for output in OUT_OF_TIME:
        assert (survivors(2, output), sorted(ran)) == ([SECOND], [0, 0, 1, 1, 2, 2])
    assert (survivors(1, OUT_OF_TIME[0]), ran) == ([], [0, 1, 2])


def test_an_error_in_one_case_ends_each_pytest_even_one_that_starts_meanwhile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plant(tmp_path, monkeypatch, 3)
    third, stopping = threading.Event(), threading.Event()
    opened: list[int] = []
    ended: dict[int, bool] = {}

    def play(run: Pytest) -> bytes:
        if run.case == 3:
            third.set()
        if run.case:
            ended[run.case] = run.killed.wait(5)
        if run.case == 3:
            stopping.set()
        return b""

    def popen(command: list[object], cwd: Path, **_: object) -> Pytest:
        opened.append(case(cwd))
        if case(cwd) == 1:
            third.wait(5)
            raise OSError("planted")
        if case(cwd) == 2:
            stopping.wait(5)
            time.sleep(0.05)
        return Pytest(play, cwd)

    monkeypatch.setattr(subprocess, "Popen", popen)
    with pytest.raises(OSError, match="planted"):
        mutate.survivors(tmp_path, "values.py", {1, 2, 3}, set())
    assert (ended.pop(2), ended.pop(3), {*ended.values()} <= {True}) == (True,) * 3
    assert (max(opened) <= 4, mutate.RUNNING) == (True, set())
    assert not mutate.STOPPING.is_set()
