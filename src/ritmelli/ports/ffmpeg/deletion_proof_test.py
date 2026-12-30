import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[4]
EXACT = Path(os.environ["RUNNER_TEMP"]) / "exact"
ENV = {**os.environ, "PYTHONPATH": str(EXACT / "src")}
URL = "https://raw.githubusercontent.com/ritmelli/ritmelli/v0.7.0/instalador/ffmpeg/bin/ffmpeg.exe"
SHA = "ff8374f4d9830ac757ad478fb268c2cb051578ef2d69ffca005667ef1b5c728a"
SHELF = "src/ritmelli/storage/shelf"
TESTS = ("deletions_test.py", "deletions_in_doubt_test.py", "audio_test.py")


def shown(capsys: pytest.CaptureFixture[str], *argv: str, cwd: Path = EXACT) -> int:
    done = subprocess.run(
        argv,
        cwd=cwd,
        env=ENV if cwd == EXACT else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    with capsys.disabled():
        print(f"\nPROOF $ {' '.join(argv)}")
        for line in done.stdout.decode("utf-8", "replace").splitlines():
            print(f"PROOF {line}")
        print(f"PROOF exit={done.returncode}")
    return done.returncode


@pytest.mark.timeout(240)
def test_the_test_files_of_the_pr(capsys: pytest.CaptureFixture[str]) -> None:
    tree = ("git", "worktree", "add", "--detach", str(EXACT), "HEAD^2")
    assert shown(capsys, *tree, cwd=ROOT) == 0
    assert shown(capsys, "git", "log", "-1", "--format=%H, parent %P") == 0
    assert shown(capsys, "git", "status", "--short") == 0
    where = "import ritmelli.storage.shelf.run as run; print(run.__file__)"
    assert shown(capsys, sys.executable, "-c", where) == 0
    files = (f"{SHELF}/{name}" for name in TESTS)
    assert shown(capsys, sys.executable, "-m", "pytest", "-v", *files) == 0


@pytest.mark.timeout(240)
def test_the_script_of_the_card(capsys: pytest.CaptureFixture[str]) -> None:
    assert shown(capsys, sys.executable, "card.py") == 0


@pytest.mark.timeout(240)
def test_the_audio_that_ffmpeg_reads_and_the_marker_that_a_process_holds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ffmpeg = tmp_path / "ffmpeg.exe"
    assert shown(capsys, "curl", "-sSfL", "--retry", "3", "-o", str(ffmpeg), URL) == 0
    assert hashlib.sha256(ffmpeg.read_bytes()).hexdigest() == SHA
    assert shown(capsys, sys.executable, "deletion_proof.py", str(ffmpeg)) == 0
