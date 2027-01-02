import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows")

ROOT = Path(__file__).parents[3]
HEAD = "35028ebc0b6557c7d5b3e467ddc141db43e10bd2"
SCRIPTS = ["cuts_measure.py", "sdk_measure.py", "threads_measure.py"]
ADDED = [f"proof/{name}" for name in SCRIPTS] + ["src/ritmelli/ports/throwaway_proof_test.py"]
WHERE = "import ritmelli, sys, comtypes; print(sys.version, ritmelli.__file__, comtypes.__version__)"


def ran(cwd: Path, *command: str, show: bool = False) -> tuple[int, str]:
    env = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}
    process = subprocess.Popen(
        command,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env | {"PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
    )
    assert process.stdout is not None
    lines = []
    for raw in process.stdout:
        line = raw.decode("utf-8", "replace").rstrip()
        lines.append(line)
        if show:
            print(line.encode("ascii", "backslashreplace").decode(), flush=True)
    return process.wait(), "\n".join(lines).strip()


@pytest.fixture(scope="module")
def copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("proof") / "head"
    for cwd, command in (
        (ROOT, ["git", "worktree", "add", "--detach", str(folder), HEAD]),
        (folder, ["uv", "sync", "--locked"]),
    ):
        code, text = ran(cwd, *command)
        assert code == 0, text
    return folder


@pytest.mark.timeout(480)
@pytest.mark.parametrize(
    ("item", "command"),
    [
        (1, ["pytest", "-v", "src/ritmelli/ports/win_volume", "src/ritmelli/ports/raw_mic"]),
        (3, ["python", str(ROOT / "proof" / "threads_measure.py")]),
        (4, ["python", str(ROOT / "proof" / "sdk_measure.py")]),
        (2, ["python", str(ROOT / "proof" / "cuts_measure.py")]),
    ],
)
def test_proof(copy: Path, item: int, command: list[str], capfd: pytest.CaptureFixture[str]) -> None:
    head = ran(copy, "git", "rev-parse", "HEAD")[1]
    added = ran(ROOT, "git", "diff", "--name-only", "HEAD^1", "HEAD")[1].split()
    where = ran(copy, "uv", "run", "python", "-c", WHERE)[1]
    with capfd.disabled():
        print(f"\nPROOF ITEM {item} on {head}\nadded to it: {added}\n{where}")
        for name in SCRIPTS:
            script = (ROOT / "proof" / name).read_bytes().replace(b"\r\n", b"\n")
            print(f"sha256 {hashlib.sha256(script).hexdigest()} {name}")
        print(f"$ uv run {' '.join(command)}", flush=True)
        code, text = ran(copy, "uv", "run", *command, show=True)
        left = ran(copy, "git", "status", "--porcelain")[1]
        print(f"PROOF ITEM {item} exit {code}, changed files left: {left!r}", flush=True)
    assert (head, added, code, left) == (HEAD, ADDED, 0, "")
    last = text.splitlines()[-1]
    if item == 1:
        assert re.fullmatch(r"=+ \d+ passed in .*=+", last), last
    if item == 2:
        assert last.endswith("25 cuts, 0 that no scenario noticed"), last
    if item == 3:
        assert (text.count("[PASS]"), text.count("[FAIL]")) == (8, 0)
    if item == 4:
        assert last.endswith(" 0 differences"), last
