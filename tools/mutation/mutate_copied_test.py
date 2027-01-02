import runpy
import signal
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import mutate
import pytest
from mutate_stopped_test import EMPTY_TREE, KINDS, PYTEST_INI, SAME
from mutate_test import TOOL, every_change

FILES = {
    ".gitignore": "filter/apo/saida/\nfilter/bench/out/\nbuild/\n",
    "filter/apo/saida/voz.dll": "built",
    "filter/bench/out/bench.dll": "built",
    "build/other.dll": "built",
}
LINUX = ("tools/proof/forked.py", "tools/proof/forked_app.py")
LEFT_OUT = [mutate.LEFT_OUT.format(path) for path in LINUX]
OTHER_SURVIVES = "other.py:1: <module>: X = [] -> pass"
SURVIVE = [f"{path}:1: <module>: X = [] -> pass" for path in LINUX]
NEIGHBOURS = {
    "pkg/a_test.py": 'TEXT = "import same"\n',
    "pkg/b_test.py": "import resame\n",
    "pkg/c_test.py": "import same_size\n",
    "pkg/same_test.py": "import os\n\nfrom pkg import same\n",
    "a_test.py": 'NAME = "Água"\n',
    "b_test.py": "import pkg.same\n",
}
READS_LOW = """import os
import subprocess
import sys

CODE = "import os, planted; assert str(planted.LOW) == os.environ['EXPECTED']"


def test_low():
    os.utime("planted.py", (0, 0))
    subprocess.run([sys.executable, "-c", CODE], check=True)
"""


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


def test_a_mutant_runs_first_the_tests_that_import_its_file_if_a_clean_run_passes_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (tmp_path / "kinds.toml").write_text(KINDS, "utf-8")
    for path, text in {"pkg/same.py": SAME, **NEIGHBOURS}.items():
        (tmp_path / path).write_text(text, "utf-8")
    ran: list[list[str]] = []
    answers = iter([None, None, None, None, b"failed", None])

    def failure(root: Path, tests: list[Path]) -> bytes | None:
        ran.append([test.relative_to(root).as_posix() for test in tests])
        return next(answers)

    monkeypatch.setattr(mutate, "failure", failure)
    for _ in range(2):
        mutate.survivors(tmp_path, "pkg/same.py", {2}, set())
    before = [*NEIGHBOURS]
    others = ["pkg/a_test.py", "pkg/b_test.py", "pkg/c_test.py", "a_test.py"]
    first = ["pkg/same_test.py", "b_test.py", *others]
    assert ran == [before, first, first, before, first, before]


@pytest.mark.timeout(40)
def test_a_python_the_tests_open_never_loads_the_bytecode_of_another_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    monkeypatch.setenv("EXPECTED", "3")
    (tmp_path / "planted_test.py").write_text(READS_LOW, "utf-8")
    survivor = "planted.py:1: <module>: 7 -> 8\n"
    assert every_change(tmp_path, "LOW, HIGH = 3, 7\n") == survivor


@pytest.mark.timeout(10)
@pytest.mark.parametrize(
    ("platform", "flags", "said"),
    [
        ("linux", [], [OTHER_SURVIVES, *SURVIVE]),
        ("linux", ["--linux-only"], SURVIVE),
        ("win32", [], [OTHER_SURVIVES, *LEFT_OUT]),
    ],
)
def test_a_file_only_linux_runs_is_changed_there_alone_or_not_and_never_on_windows(
    platform: str,
    flags: list[str],
    said: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (tmp_path / "kinds.toml").write_text(KINDS, "utf-8")
    for name in ("other.py", *LINUX):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("X = []\n", "utf-8")
    for git in (["git", "init", "-q"], ["git", "add", "-A"]):
        subprocess.run(git, cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(signal, "signal", Mock())
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "argv", [str(TOOL), EMPTY_TREE, *flags])
    with pytest.raises(SystemExit) as done:
        runpy.run_path(str(TOOL), run_name="__main__")
    assert (capsys.readouterr().out.splitlines(), done.value.code) == (said, 1)
