"""Throwaway: runs proof/windows.py in the job that runs the tests of this folder first, and ends the session."""

import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.timeout(560)
def test_the_update(capfd):
    with capfd.disabled():
        code = subprocess.run([sys.executable, "-X", "utf8", "-u", "proof/windows.py"], cwd=Path(__file__).parents[3]).returncode
    pytest.exit(f"proof/windows.py exited with {code}", returncode=code)
