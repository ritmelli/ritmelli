import _thread
import signal
import subprocess
import threading
import time
from pathlib import Path

import mutate
import pytest
from mutate_stopped_test import CHANGES, VALUES, case, plant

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
    def ran(
        cores: int, lines: set[int], copies: list[str], caught: bytes | None
    ) -> int:
        together = threading.Barrier(len(copies), timeout=5)
        names: list[str] = []

        def failure(copy: Path, tests: list[Path], *_: str) -> bytes | None:
            assert tests == [copy / "values_test.py"]
            if (copy / "values.py").read_text("utf-8") == VALUES:
                return None
            names.append(copy.name)
            together.wait()
            return caught

        monkeypatch.setattr(mutate, "failure", failure)
        plant(tmp_path / str(cores), monkeypatch, cores)
        found = mutate.survivors(tmp_path / str(cores), "values.py", lines, set())
        assert found == ([] if caught else [*CHANGES.values()][: 2 * len(lines)])
        made = sorted(each.name for each in tmp_path.glob(f"{cores}*"))
        assert (made, sorted({*names})) == (copies, copies)
        return len(names)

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
