import _thread
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path

import mutate
import pytest
from mutate_stopped_test import CHANGES, FIRST, VALUES, case, plant

FILES = {
    ".gitignore": "filter/apo/saida/\nfilter/bench/out/\nbuild/\n",
    "filter/apo/saida/voz.dll": "built",
    "filter/bench/out/bench.dll": "built",
    "build/other.dll": "built",
}
FAILING = "values.py: the tests the check runs for it fail with no change"


@pytest.mark.timeout(10)
def test_a_built_dll_goes_to_the_copy_and_another_ignored_file_does_not(
    tmp_path: Path,
) -> None:
    root, into = tmp_path / "root", tmp_path / "into"
    for path, text in FILES.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, "utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    mutate.copied(root, into)
    found = [each for each in into.rglob("*") if each.is_file()]
    copies = [each.relative_to(into).as_posix() for each in found]
    built = ["filter/apo/saida/voz.dll", "filter/bench/out/bench.dll"]
    assert sorted(copies) == [".gitignore", *built]


def test_as_many_changes_run_at_once_as_cores_each_in_its_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ran(cores: int, lines: set[int], names: list[str], caught: bytes | None) -> int:
        together = threading.Barrier(len(names), timeout=5)
        used: list[str] = []

        def failure(copy: Path, tests: list[Path], *_: str) -> bytes | None:
            assert tests == [copy / "values_test.py"]
            if (copy / "values.py").read_text("utf-8") == VALUES:
                return None
            used.append(copy.name)
            together.wait()
            return caught

        monkeypatch.setattr(mutate, "failure", failure)
        plant(tmp_path / str(cores), monkeypatch, cores)
        found = mutate.survivors(tmp_path / str(cores), "values.py", lines, set())
        assert found == ([] if caught else [*CHANGES.values()][: 2 * len(lines)])
        made = sorted(each.name for each in tmp_path.glob(f"{cores}*"))
        assert (made, sorted({*used})) == (names, names)
        return len(used)

    assert ran(3, {1, 2, 3}, ["3", "3-1", "3-2"], None) == 6
    assert ran(8, {1}, ["8", "8-1"], None) == 2
    assert ran(1, {1}, ["1"], b"caught") == 2


def test_ctrl_c_while_other_changes_run_starts_no_later_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[int] = []

    def failure(copy: Path, tests: list[Path], *_: str) -> bytes | None:
        ran.append(case(copy))
        if case(copy) == 2:
            time.sleep(0.2)
            _thread.interrupt_main()
        if case(copy) > 2:
            mutate.STOPPING.wait(1)
        return b"beside others" if case(copy) == 1 else None

    plant(tmp_path, monkeypatch, 2)
    monkeypatch.setattr(mutate, "failure", failure)
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    with pytest.raises(KeyboardInterrupt):
        mutate.survivors(tmp_path, "values.py", {1, 2, 3}, set())
    signal.signal(signal.SIGINT, before)
    assert max(ran) < 5


@pytest.mark.parametrize("first", [None, b"failed"])
def test_after_an_error_only_an_earlier_change_starts_and_none_runs_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first: bytes | None
) -> None:
    after_the_error = threading.Event()
    told: list[int | str] = []

    def late(run: Callable[..., object], *of: int) -> object:
        assert of != (0,) or after_the_error.wait(5)
        return run(*of)

    def failure(copy: Path, tests: list[Path], *_: str) -> bytes | None:
        told.append(case(copy))
        if case(copy) == 1:
            return first
        pool.submit(after_the_error.set)
        raise OSError("planted")

    plant(tmp_path, monkeypatch, 2)
    monkeypatch.setattr(mutate, "failure", failure)
    monkeypatch.setattr(mutate, "shown", told.append)
    planned = [(line, source.encode()) for source, line in CHANGES.items()]
    with pytest.raises(OSError, match="planted"), mutate.side_by_side(2) as pool:
        monkeypatch.setattr(pool, "submit", partial(pool.submit, late))
        mutate.uncaught(pool, "values.py", planned, mutate.copies(tmp_path, 2))
    assert told == ([2, 1] if first else [2, 1, FIRST])


@pytest.mark.timeout(10)
def test_a_syntax_error_shows_what_its_tests_say_before_it_stops_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    plant(tmp_path, monkeypatch, 2)
    (tmp_path / "values.py").write_text("A =\n", "utf-8")
    (tmp_path / "conftest.py").write_text("import values\n", "utf-8")
    assert mutate.survivors(tmp_path, "values.py", {1}, set()) == [FAILING]
    assert "SyntaxError" in capsys.readouterr().err
    (tmp_path / "values_test.py").unlink()
    with pytest.raises(SyntaxError):
        mutate.survivors(tmp_path, "values.py", {1}, set())
