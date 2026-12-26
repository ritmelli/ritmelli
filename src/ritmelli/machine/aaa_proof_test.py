"""Throwaway: the part of the proof card that proof/part.txt names, on the runner of the job
that runs the tests of this folder. It ends the session, so no other test runs after it."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.skipif(sys.platform != "win32", reason="the part needs Windows")
@pytest.mark.timeout(560)
def test_the_part_of_the_card(capfd: pytest.CaptureFixture[str]) -> None:
    command = [sys.executable, "-u", str(ROOT / "proof" / "windows.py")]
    began = time.monotonic()
    with capfd.disabled():
        print()
        with subprocess.Popen(
            command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        ) as part:
            assert part.stdout is not None
            for line in part.stdout:
                said = line.decode("utf-8", "replace").rstrip()
                text = said.encode("ascii", "backslashreplace").decode()
                print(f"{time.monotonic() - began:6.1f} {text}", flush=True)
        print(f"the part exited with {part.returncode}", flush=True)
    pytest.exit(f"the part exited with {part.returncode}", returncode=part.returncode)
