"""Times the cases of merged commits one, two and four at once. For a throwaway run only."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).parent
COMMITS = (("3d55afb7b", "12"), ("7c78f272a", "12"), ("2ff535c59", "8"))
PATHS = (
    "src/ritmelli/audio/core/mixer.py",
    "src/ritmelli/ports/sound_device/start.py",
    "src/ritmelli/ports/process/child.py",
    "src/ritmelli/ports/session/run.py",
    "src/ritmelli/storage/saves.py",
)
WIDTHS = "1,2,4,4,2,1"
LIMIT = 75 * 60


def run() -> int:
    os.environ["MUTATE"] = str(HERE)
    sys.path.insert(0, str(HERE))
    import measure

    started = time.monotonic()
    _, wall, used = measure.timed(lambda: time.sleep(10))
    print(f"idle: {wall} s, cpu {used} s", flush=True)
    here = Path.cwd()

    def go(where: Path, *argv: str) -> None:
        if time.monotonic() - started < LIMIT:
            done = subprocess.run([sys.executable, *argv], cwd=where, timeout=LIMIT)
            print(f"{argv[1:]}: exit {done.returncode}, {time.monotonic() - started:.0f} s", flush=True)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        trees = {}
        for commit, _ in COMMITS:
            trees[commit] = Path(folder) / commit
            subprocess.run(["git", "fetch", "-q", "--depth=2", "origin", FULL[commit]], cwd=here, check=True, timeout=120)
            subprocess.run(["git", "worktree", "add", "-q", "--detach", trees[commit], FULL[commit]], cwd=here, check=True, timeout=120)
        for commit, most in COMMITS[:2]:
            go(trees[commit], str(HERE / "measure.py"), most, WIDTHS, commit)
        for path in PATHS:
            go(here, str(HERE / "more.py"), "beside", path, "8", "4")
        for commit, most in COMMITS[2:]:
            go(trees[commit], str(HERE / "measure.py"), most, WIDTHS, commit)
    return 0


FULL = {
    "3d55afb7b": "3d55afb7befcd7964344cc44a3f9efbfce086c31",
    "7c78f272a": "7c78f272af1967a562ec84f4b14c3534b41b3714",
    "2ff535c59": "2ff535c59dc1330019a799642b71c8e4a6be8f7f",
}
