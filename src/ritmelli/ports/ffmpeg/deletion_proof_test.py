import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[4]
URL = "https://raw.githubusercontent.com/ritmelli/ritmelli/v0.7.0/instalador/ffmpeg/bin/ffmpeg.exe"
SHA = "ff8374f4d9830ac757ad478fb268c2cb051578ef2d69ffca005667ef1b5c728a"


def shown(capsys: pytest.CaptureFixture[str], *argv: str) -> int:
    done = subprocess.run(
        argv, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False
    )
    with capsys.disabled():
        print(f"\nPROOF $ {' '.join(argv)}")
        for line in done.stdout.decode("utf-8", "replace").splitlines():
            print(f"PROOF {line}")
        print(f"PROOF exit={done.returncode}")
    return done.returncode


@pytest.mark.timeout(240)
def test_the_scenarios_of_deletions_test(capsys: pytest.CaptureFixture[str]) -> None:
    assert shown(capsys, "git", "rev-parse", "HEAD^1") == 0
    assert shown(capsys, "git", "diff", "--stat", "HEAD^1", "HEAD") == 0
    file = "src/ritmelli/storage/shelf/deletions_test.py"
    assert shown(capsys, sys.executable, "-m", "pytest", "-v", file) == 0


@pytest.mark.timeout(240)
def test_the_file_that_a_running_ffmpeg_reads(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ffmpeg = tmp_path / "ffmpeg.exe"
    assert shown(capsys, "curl", "-sSfL", "--retry", "3", "-o", str(ffmpeg), URL) == 0
    assert hashlib.sha256(ffmpeg.read_bytes()).hexdigest() == SHA
    assert shown(capsys, sys.executable, "deletion_proof.py", str(ffmpeg)) == 0
