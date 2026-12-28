import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
ADDED = [
    "proof/cuts_measure.py",
    "proof/real_measure.py",
    "proof/sdk_measure.py",
    "src/ritmelli/ports/throwaway_proof_test.py",
]
WHERE = "import ritmelli, sys; print(sys.version, ritmelli.__file__)"
CARD = ["pytest", "-v", "src/ritmelli/ports/win_volume"]


def ran(cwd: Path, *command: str) -> tuple[int, str]:
    env = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}
    done = subprocess.run(
        command,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env | {"PYTHONIOENCODING": "utf-8"},
        timeout=420,
    )
    text = done.stdout.decode("utf-8", "replace").replace("\r", "")
    return done.returncode, text.strip()


@pytest.fixture(scope="module")
def copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("proof") / "head"
    code, text = ran(ROOT, "git", "worktree", "add", "--detach", str(folder), "HEAD^1")
    assert code == 0, text
    code, text = ran(folder, "uv", "sync", "--locked")
    assert code == 0, text
    return folder


@pytest.mark.timeout(450)
@pytest.mark.parametrize(
    ("item", "command"),
    [
        (1, CARD),
        (2, ["python", str(ROOT / "proof" / "cuts_measure.py")]),
        (3, ["python", str(ROOT / "proof" / "sdk_measure.py")]),
        (5, ["python", str(ROOT / "proof" / "real_measure.py")]),
    ],
)
def test_proof(
    copy: Path, item: int, command: list[str], capfd: pytest.CaptureFixture[str]
) -> None:
    head = ran(copy, "git", "rev-parse", "HEAD")[1]
    added = ran(ROOT, "git", "diff", "--name-only", "HEAD^1", "HEAD")[1].split()
    where = ran(copy, "uv", "run", "python", "-c", WHERE)[1]
    code, text = ran(copy, "uv", "run", *command)
    left = ran(copy, "git", "status", "--porcelain")[1]
    with capfd.disabled():
        print(f"\nPROOF ITEM {item} on {head}\nadded to it: {added}\n{where}")
        print(f"$ uv run {' '.join(command)}")
        if item == 2 and code == 0:
            text = "\n".join(line[:210] for line in text.splitlines()
                             if line.startswith(("##### CUT", "CONTROL:", "=> ", "exit ", "E  ", "TimeoutError: "))
                             or "cuts, wrong:" in line)
        print(text)
        print(f"PROOF ITEM {item} exit {code}, changed files left: {left!r}")
    assert (added, code, left) == (ADDED, 0, "")
    if item == 1:
        last = text.splitlines()[-1]
        assert re.fullmatch(r"=+ \d+ passed in .*=+", last), last
