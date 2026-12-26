import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
ADDED = ["proof/closing.py", "proof/links.py", "src/ritmelli/machine/throwaway_proof_test.py"]


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.mark.timeout(120)
@pytest.mark.parametrize("script", ["links.py", "closing.py"])
def test_proof(script: str, capsys: pytest.CaptureFixture[str]) -> None:
    ran = subprocess.run(
        [sys.executable, f"proof/{script}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=110,
    )
    with capsys.disabled():
        print(f"\nPROOF {script} on {sys.platform}, exit {ran.returncode}")
        print("PROOF first parent", git("rev-parse", "HEAD^1"))
        print("PROOF added", git("diff", "--name-only", "HEAD^1", "HEAD").split())
        print(ran.stdout + ran.stderr)
    assert git("diff", "--name-only", "HEAD^1", "HEAD").split() == ADDED
    assert ran.returncode == 0
