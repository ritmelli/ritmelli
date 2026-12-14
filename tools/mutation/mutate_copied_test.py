import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import mutate
import pytest

FILES = {
    ".gitignore": "filter/apo/saida/\nbuild/\n",
    "filter/apo/saida/voz.dll": "built",
    "build/other.dll": "built",
}
READ = [sys.executable, "-c", "import pkg.planted as planted; print(planted.X)"]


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
    assert sorted(copies) == [".gitignore", "filter/apo/saida/voz.dll"]


@pytest.mark.timeout(10)
def test_a_copied_module_starts_compiled_and_a_mutant_of_its_size_and_time_is_read(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, into = tmp_path / "root", tmp_path / "into"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "planted.py").write_text("X = 1\n", "utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    module = mutate.copied(root, into) / "pkg" / "planted.py"
    compiled = Path(importlib.util.cache_from_source(module)).is_file()
    stamp = module.stat()
    module.write_text("X = 2\n", "utf-8")
    os.utime(module, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    read = subprocess.run(READ, cwd=into, capture_output=True, text=True, timeout=5)
    assert (compiled, read.stdout, capsys.readouterr().out) == (True, "2\n", "")
