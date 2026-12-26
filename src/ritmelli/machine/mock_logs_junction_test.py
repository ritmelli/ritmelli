import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="NTFS junctions")

SAYS = "is or leads into the data folder of this PC"


def junction(path: Path, target: Path, /) -> None:
    made = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(path), str(target)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert path.is_junction(), made.stdout


@pytest.mark.timeout(120)
@pytest.mark.parametrize("case", ["draft to installed", "both to a third", "none"])
def test_mock_data_with_a_real_junction_in_logs(
    case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    local, draft, third = (tmp_path / name for name in ("local", "draft", "third"))
    real, given = local / "Ritmelli" / "logs", draft / "Ritmelli" / "logs"
    for folder in (real.parent, given.parent, third):
        folder.mkdir(parents=True)
    if case == "both to a third":
        junction(real, third)
        junction(given, third)
    else:
        real.mkdir()
        if case == "draft to installed":
            junction(given, real)
    (real / "diagnostics.jsonl").write_text("{}\n", "utf-8")
    before = {p: p.is_file() and p.read_bytes() for p in local.rglob("*")}
    done = subprocess.run(
        [sys.executable, "-m", "ritmelli.app", "--mock", "--data", str(draft)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        env={**os.environ, "LOCALAPPDATA": str(local)},
    )
    with capsys.disabled():
        print(f"\nPROOF {case}: exit {done.returncode}")
        print(f"PROOF   junctions: installed {real.is_junction()}", end=", ")
        print(f"draft {given.is_junction()}")
        print(f"PROOF   stdout: {done.stdout.strip()[:120]!r}")
        print(f"PROOF   stderr: {done.stderr.strip()!r}")
    assert {p: p.is_file() and p.read_bytes() for p in local.rglob("*")} == before
    if case == "none":
        assert done.returncode == 0
        assert '"pc": "http://127.0.0.1:' in done.stdout
        assert SAYS not in done.stderr
    else:
        assert done.returncode == 2
        assert SAYS in done.stderr
        assert not done.stdout
