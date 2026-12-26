import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
OLD = "30053497364894271138228929b1bf2546c425cb"
ADDED = [
    "proof/closing.py",
    "proof/last_wait.py",
    "proof/links.py",
    "proof/single_instance_40a555f.py",
    "src/ritmelli/machine/throwaway_proof_test.py",
]


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.mark.timeout(120)
@pytest.mark.parametrize(
    "script",
    [["links.py"], ["closing.py"], ["last_wait.py", "head"], ["last_wait.py", "40a555f"]],
)
def test_proof(script: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    name, *args = script
    ran = subprocess.run(
        [sys.executable, f"proof/{name}", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=110,
    )
    added = git("diff", "--name-only", "HEAD^1", "HEAD").split()
    old = git("hash-object", "proof/single_instance_40a555f.py")
    with capsys.disabled():
        print(f"\nPROOF {' '.join(script)} on {sys.platform}, exit {ran.returncode}")
        print("PROOF first parent", git("rev-parse", "HEAD^1"))
        print("PROOF added", added, "old module blob", old)
        print(ran.stdout + ran.stderr)
    assert (added, old) == (ADDED, OLD)
    assert ran.returncode == 0
