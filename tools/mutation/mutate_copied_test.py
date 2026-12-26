import multiprocessing
import subprocess
import threading
from pathlib import Path

import mutate
import pytest
from mutate_stopped_test import CHANGES, VALUES, plant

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


def ran(
    root: Path, monkeypatch: pytest.MonkeyPatch, lines: set[int], alone: bytes | None
) -> tuple[list[str], list[str]]:
    copies = min(multiprocessing.cpu_count(), 2 * len(lines))
    together = threading.Barrier(copies, timeout=5)
    names: list[str] = []

    def failure(copy: Path, tests: list[Path]) -> bytes | None:
        assert tests == [copy / "values_test.py"]
        names.append(copy.name)
        if len(names) > copies:
            return alone
        assert (copy / "values.py").read_text("utf-8") == VALUES
        together.wait()
        return b"beside others" if copy.name.endswith("1") else None

    monkeypatch.setattr(mutate, "failure", failure)
    found = mutate.survivors(root, "values.py", lines, set())
    return found, [*sorted(names[:copies]), *names[copies:]]


def test_tests_that_fail_with_no_change_beside_others_and_alone_stop_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    for cores, lines, names, output in (
        (3, {1, 2, 3}, ["3", "3-1", "3-2", "3"], "alone"),
        (8, {1}, ["8", "8-1", "8"], "alone"),
        (1, {1}, ["1"], "beside others"),
    ):
        plant(tmp_path / str(cores), monkeypatch, cores)
        found = ran(tmp_path / str(cores), monkeypatch, lines, b"alone")
        assert found == ([FAILING], names)
        assert capfd.readouterr() == (f"{FAILING}\n", output)


def test_tests_that_fail_only_beside_others_judge_the_cases_one_at_a_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "3"
    plant(root, monkeypatch, 3)
    found, names = ran(root, monkeypatch, {1, 2, 3}, None)
    assert found == [*CHANGES.values()]
    assert names == ["3", "3-1", "3-2", *["3"] * 7]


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
