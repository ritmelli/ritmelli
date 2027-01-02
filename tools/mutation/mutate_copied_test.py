import subprocess
from pathlib import Path

import mutate
import pytest
from mutate_test import every_change

FILES = {
    ".gitignore": "filter/apo/saida/\nfilter/bench/out/\nbuild/\n",
    "filter/apo/saida/voz.dll": "built",
    "filter/bench/out/bench.dll": "built",
    "build/other.dll": "built",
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


@pytest.mark.timeout(40)
def test_a_python_the_tests_open_never_loads_the_bytecode_of_another_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    monkeypatch.setenv("EXPECTED", "3")
    (tmp_path / "planted_test.py").write_text(READS_LOW, "utf-8")
    survivor = "planted.py:1: <module>: 7 -> 8\n"
    assert every_change(tmp_path, "LOW, HIGH = 3, 7\n") == survivor
