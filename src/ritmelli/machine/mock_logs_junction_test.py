import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SAYS = "is or leads into the data folder of this PC"
APP = ["-m", "ritmelli.app", "--mock", "--data"]
BEFORE_2507 = """
import sys
from ritmelli.storage.legacy import folder
from ritmelli.transports import mock

def is_real(given, base, /):
    reals = [(base / n / p).resolve() for n in ("Ritmelli", "Vitrola") for p in ("", "library")]
    paths = (given, given / "library")
    return any(p.resolve().is_relative_to(real) for p in paths for real in reals)

folder.is_real = is_real
sys.exit(mock.main(["--data", sys.argv[1]]))
"""


def link(path: Path, target: Path, /) -> None:
    if sys.platform == "win32":
        command = ["cmd", "/c", "mklink", "/J", str(path), str(target)]
        subprocess.run(command, capture_output=True, check=True)
        assert path.is_junction()
    else:
        path.symlink_to(target, target_is_directory=True)
        assert path.is_symlink()


def seen(file: Path, /) -> tuple[int, int, str, list[str]]:
    told = file.stat()
    digest = hashlib.sha256(file.read_bytes()).hexdigest()
    return told.st_size, told.st_mtime_ns, digest, sorted(os.listdir(file.parent))


@pytest.mark.timeout(120)
@pytest.mark.parametrize("guard", ["now", "before #2507"])
@pytest.mark.parametrize("case", ["draft to installed", "both to a third", "none"])
def test_mock_data_with_a_real_link_in_logs(
    case: str, guard: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    local, draft, third = (tmp_path / name for name in ("local", "draft", "third"))
    real, given = local / "Ritmelli" / "logs", draft / "Ritmelli" / "logs"
    for folder in (real.parent, given.parent, third):
        folder.mkdir(parents=True)
    if case == "both to a third":
        link(real, third)
        link(given, third)
    else:
        real.mkdir()
        if case == "draft to installed":
            link(given, real)
    file = real / "diagnostics.jsonl"
    file.write_text('{"kind": "start", "previous": null}\n', "utf-8")
    os.utime(file, ns=(1_700_000_000_000_000_000,) * 2)
    before = seen(file)
    given_command = APP if guard == "now" else ["-c", BEFORE_2507]
    done = subprocess.run(
        [sys.executable, *given_command, str(draft)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        env={**os.environ, "LOCALAPPDATA": str(local), "HOME": str(local)},
    )
    after = seen(file)
    with capsys.disabled():
        print(f"\nPROOF {sys.platform} | {case} | guard {guard}: exit {done.returncode}")
        print(f"PROOF   installed before {before[0]} B {before[1]} {before[2][:16]} {before[3]}")
        print(f"PROOF   installed after  {after[0]} B {after[1]} {after[2][:16]} {after[3]}")
        print(f"PROOF   stdout {done.stdout.strip()[:60]!r}")
        print(f"PROOF   stderr {done.stderr.strip()[-160:]!r}")
    if case == "none":
        assert done.returncode == 0
        assert '"pc": "http://127.0.0.1:' in done.stdout
        assert after == before
        lines = (given / "diagnostics.jsonl").read_text("utf-8").splitlines()
        records = [json.loads(line) for line in lines]
        with capsys.disabled():
            print(f"PROOF   draft {[each['kind'] for each in records]} {records[-1]}")
        assert (records[0]["kind"], records[-1]["kind"]) == ("start", "end")
        assert records[-1]["cause"] == "closed"
    elif guard == "now":
        assert done.returncode == 2
        assert SAYS in done.stderr
        assert not done.stdout
        assert after == before
    else:
        assert done.returncode == 0
        assert after[0] > before[0]
        assert after[2] != before[2]
