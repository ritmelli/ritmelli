import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
TEMP = Path(os.environ["RUNNER_TEMP"])
URL = "https://raw.githubusercontent.com/ritmelli/ritmelli/v0.7.0/instalador/ffmpeg/bin/ffmpeg.exe"
SHA = "ff8374f4d9830ac757ad478fb268c2cb051578ef2d69ffca005667ef1b5c728a"
PROOF = ROOT / "closing_proof"
PARTS = (PROOF / "parts.txt").read_text("utf-8").split("\n")


@pytest.mark.timeout(560)
def test_each_part(capsys: pytest.CaptureFixture[str]) -> None:
    def shown(*argv: str, cwd: Path = ROOT, tree: Path = ROOT) -> None:
        env = {**os.environ, "PYTHONPATH": str(tree / "src"), "PYTHONIOENCODING": "utf-8"}
        with capsys.disabled():
            print(f"\nPROOF $ {' '.join(argv)}", flush=True)
            child = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            assert child.stdout is not None
            for line in child.stdout:
                print("PROOF", line.decode("utf-8", "replace").rstrip(), flush=True)
            print(f"PROOF exit={child.wait()}", flush=True)

    trees = {"head": TEMP / "head", "main": TEMP / "main"}
    for name, ref in (("head", "HEAD^2"), ("main", "HEAD^1")):
        shown("git", "worktree", "add", "-q", "--detach", str(trees[name]), ref)
        shown("git", "log", "-1", "--format=%H %s", cwd=trees[name])
    ffmpeg = TEMP / "ffmpeg.exe"
    shown("curl", "-sSfL", "--retry", "3", "-o", str(ffmpeg), URL)
    assert hashlib.sha256(ffmpeg.read_bytes()).hexdigest() == SHA
    for part in PARTS:
        if part.strip():
            tree, script, *args = part.split()
            given = [str(ffmpeg) if each == "FFMPEG" else each for each in args]
            argv = [sys.executable, *(["-m", "pytest"] if script == "pytest" else [str(PROOF / script)]), *given]
            shown(*argv, cwd=trees[tree], tree=trees[tree])
    pytest.exit("the parts of this proof ended", returncode=1)
