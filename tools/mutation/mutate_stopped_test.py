import multiprocessing
import subprocess
import sys
import threading
import time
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
FIRST, SECOND, _, FOURTH, *_ = CHANGES.values()
BUSY = """import tempfile
from pathlib import Path

import values

RAN = Path(__file__).parents[1]


def test_quick():
    tempfile.mkdtemp("quick", dir=RAN)


def test_busy():
    tempfile.mkdtemp("busy", dir=RAN)
    if values.A == 2:
        assert (RAN / "late").exists() or (RAN / "late").mkdir()
"""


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

    def failure(root: Path, tests: list[Path], *_: str) -> None:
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

    def failure(root: Path, tests: list[Path], *_: str) -> None:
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


def test_a_failure_beside_others_counts_only_when_it_repeats_with_nothing_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "copy"
    plant(root, monkeypatch, 2)
    answers: list[list[bytes | None]] = [
        [None],
        [b"beside others", b"again"],
        [b"beside others", None, None],
        [b"beside others", None, b"another test"],
        [None],
    ]
    again = threading.Event()
    ran: list[tuple[int | str, ...]] = []

    def failure(copy: Path, tests: list[Path], *options: str) -> bytes | None:
        ran.append((case(copy), copy.name, *options))
        if "--lf" in options:
            again.set()
        if case(copy) == 4:
            assert not again.wait(0.1)
        return answers[case(copy)].pop(0)

    monkeypatch.setattr(mutate, "failure", failure)
    found = mutate.survivors(root, "values.py", {1, 2}, set())
    first, second, third = (
        f"-ocache_dir={root / '.pytest_cache' / str(n)}" for n in range(3)
    )
    assert (found, ran[5:]) == (
        [SECOND, FOURTH],
        [
            (1, "copy", first, "--lf"),
            (2, "copy", second, "--lf"),
            (2, "copy", second),
            (3, "copy", third, "--lf"),
            (3, "copy", third),
        ],
    )


@pytest.mark.timeout(20)
def test_only_the_test_that_failed_runs_again_until_it_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plant(tmp_path / "copy", monkeypatch, 2)
    (tmp_path / "copy/values_test.py").write_text(BUSY, "utf-8")
    assert mutate.survivors(tmp_path / "copy", "values.py", {1}, set()) == [SECOND]
    ran = [len([*tmp_path.glob(f"*{name}")]) for name in ("quick", "busy")]
    assert ran == [4, 6]


def test_an_error_in_one_case_ends_each_pytest_even_one_that_starts_meanwhile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plant(tmp_path, monkeypatch, 3)
    second, third, stopping = (threading.Event() for _ in range(3))
    opened: list[int] = []
    ended: dict[int, bool] = {}

    class Pytest:
        returncode = 0

        def __init__(self, command: list[object], cwd: Path, **_: object) -> None:
            self.case = case(cwd)
            self.killed = threading.Event()
            opened.append(self.case)
            if self.case == 1:
                third.wait(5)
                raise OSError("planted")
            if self.case == 2:
                stopping.wait(5)

        def __enter__(self) -> "Pytest":
            return self

        def __exit__(self, *_: object) -> None:
            pass

        def communicate(self, timeout: float) -> tuple[bytes, None]:
            if self.case:
                (second if self.case == 2 else third).set()
                killed = self.killed.wait(5)
                time.sleep(0.05)
                ended[self.case] = killed
            return b"", None

        def kill(self) -> None:
            self.killed.set()
            if self.case == 3:
                stopping.set()
                second.wait(5)

    monkeypatch.setattr(subprocess, "Popen", Pytest)
    with pytest.raises(OSError, match="planted"):
        mutate.survivors(tmp_path, "values.py", {1, 2, 3}, set())
    assert (ended.pop(2), ended.pop(3), {*ended.values()} <= {True}) == (True,) * 3
    assert (max(opened) <= 4, mutate.RUNNING) == (True, set())
    assert not mutate.STOPPING.is_set()
