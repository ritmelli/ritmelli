import sys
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
NEIGHBOURS = {
    "pkg/a_test.py": 'TEXT = "import same"\n',
    "pkg/b_test.py": "import resame\n",
    "pkg/c_test.py": "import same_size\n",
    "pkg/same_test.py": "import os\n\nfrom pkg import other, same\n",
    "a_test.py": 'NAME = "Água"\n',
    "b_test.py": "import pkg.same\n",
}


def test_a_survivor_shows_before_a_run_stopped_at_the_next_mutant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (tmp_path / "kinds.toml").write_text(KINDS, "utf-8")
    (tmp_path / "same.py").write_text(SAME, "utf-8")
    passing: list[None] = [None, None]

    def failure(root: Path, tests: list[Path]) -> None:
        if not passing:
            raise TimeoutError
        return passing.pop()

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


def test_a_mutant_runs_first_the_tests_that_import_its_file_and_a_clean_run_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (tmp_path / "kinds.toml").write_text(KINDS, "utf-8")
    for path, text in {"pkg/same.py": SAME, **NEIGHBOURS}.items():
        (tmp_path / path).write_text(text, "utf-8")
    ran: list[list[str]] = []

    def failure(root: Path, tests: list[Path]) -> bytes | None:
        ran.append([test.relative_to(root).as_posix() for test in tests])
        return b"caught" if len(ran) > 1 else None

    monkeypatch.setattr(mutate, "failure", failure)
    assert mutate.survivors(tmp_path, "pkg/same.py", {2}, set()) == []
    importing = ["pkg/same_test.py", "b_test.py"]
    others = ["pkg/a_test.py", "pkg/b_test.py", "pkg/c_test.py", "a_test.py"]
    assert ran == [[*NEIGHBOURS], [*importing, *others]]
