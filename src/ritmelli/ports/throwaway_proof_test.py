import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows")

ROOT = Path(__file__).parents[3]
KITS = Path("C:/Program Files (x86)/Windows Kits/10/Include")


def ran(cwd: Path, *command: str) -> tuple[int, str]:
    env = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}
    done = subprocess.run(
        command,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env | {"PYTHONIOENCODING": "utf-8"},
        timeout=200,
    )
    return done.returncode, done.stdout.decode("utf-8", "replace").replace("\r", "").strip()


@pytest.mark.timeout(450)
def test_proof(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    copy = tmp_path / "head"
    head = (ROOT, ["git", "worktree", "add", "--detach", str(copy), "35028ebc0b6557c7d5b3e467ddc141db43e10bd2"])
    for cwd, command in (head, (copy, ["uv", "sync", "--locked"])):
        code, text = ran(cwd, *command)
        assert code == 0, text
    with capfd.disabled():
        print("\nPROOF on", ran(copy, "git", "rev-parse", "HEAD")[1])
        for name in ("sdk_measure.py", "sdk_diagnostic.py"):
            code, text = ran(copy, "uv", "run", "python", str(ROOT / "proof" / name))
            print(f"$ uv run python proof/{name}\n{text}\nPROOF {name} exit {code}")
        for header in sorted(KITS.glob("*/um/endpointvolume.h")):
            lines = header.read_text("utf-8", "replace").splitlines()
            start = next(i for i, line in enumerate(lines) if "struct AUDIO_VOLUME_NOTIFICATION_DATA" in line)
            print(header, *lines[start : start + 9], sep="\n")
        print("PROOF left:", repr(ran(copy, "git", "status", "--porcelain")[1]), flush=True)
