import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
RUN = ROOT / "src/ritmelli/ports/win_volume/run.py"
FILES = ["volume_test.py", "run_test.py"]
SCENARIOS = [
    *["-m", "pytest", "-v", "-p", "no:cacheprovider"],
    *[f"src/ritmelli/ports/win_volume/{name}" for name in FILES],
]


def ran(argv: list[str]) -> tuple[int, str]:
    env = os.environ | {"PYTHONUTF8": "1", "PYTHONPATH": str(ROOT / "src")}
    done = subprocess.run(
        [sys.executable, *argv],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    return done.returncode, done.stdout


@pytest.mark.skipif(sys.platform != "win32", reason="the real comtypes")
@pytest.mark.timeout(480)
def test_the_card_through_the_real_comtypes(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    head = ran(SCENARIOS)
    kept = shutil.copy2(RUN, tmp_path / "run.py")
    try:
        shutil.copyfile(ROOT / "proof/base_run.py", RUN)
        base = ran(SCENARIOS)
    finally:
        shutil.copy2(kept, RUN)
    absences = ran(["proof/all_absences.py"])
    with capfd.disabled():
        for name, (code, said) in {
            "SCENARIOS ON THE HEAD": head,
            "SCENARIOS WITH THE RUN.PY OF THE BASE": base,
            "ABSENCES": absences,
        }.items():
            print(f"\n=== {name}, exit {code}\n{said}", flush=True)
    new = "test_a_level_asked_with_the_mic_away_is_written_once_and_only_to_it"
    assert (head[0], base[0], absences[0]) == (0, 1, 0)
    assert "9 passed" in head[1] and "skipped" not in head[1]
    assert "1 failed, 8 passed" in base[1] and f"{new} FAILED" in base[1]
