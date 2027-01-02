import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
BASE = "3d55afb7befcd7964344cc44a3f9efbfce086c31"
WHERE = "import ritmelli.storage.shelf.run as run; print(run.__file__)"


def shown(capsys: pytest.CaptureFixture[str], *argv: str, src: Path = ROOT) -> int:
    done = subprocess.run(
        argv,
        cwd=src,
        env={**os.environ, "PYTHONPATH": str(src / "src")},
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
def test_the_tree_is_the_head_of_the_pr_plus_the_proof(capsys: pytest.CaptureFixture[str]) -> None:
    assert shown(capsys, "git", "rev-parse", "HEAD^1") == 0
    assert shown(capsys, "git", "diff", "--stat", "HEAD^1") == 0
    assert shown(capsys, "git", "hash-object", "card.py") == 0
    assert shown(capsys, sys.executable, "-VV") == 0
    assert shown(capsys, sys.executable, "-c", WHERE) == 0


@pytest.mark.timeout(240)
def test_what_the_refusal_does_and_how_it_is_undone(capsys: pytest.CaptureFixture[str]) -> None:
    assert shown(capsys, sys.executable, "as_a_person.py", "probe.py") == 0


@pytest.mark.timeout(240)
def test_the_script_with_a_refusal_that_can_be_undone(capsys: pytest.CaptureFixture[str]) -> None:
    assert shown(capsys, "git", "diff", "--no-index", "card.py", "card_variant.py") == 1
    base = Path(os.environ["RUNNER_TEMP"]) / "base"
    assert shown(capsys, "git", "fetch", "--depth=1", "origin", BASE) == 0
    assert shown(capsys, "git", "worktree", "add", "--detach", str(base), BASE) == 0
    for name in ("card_variant.py", "as_a_person.py"):
        (base / name).write_bytes((ROOT / name).read_bytes())
    assert shown(capsys, sys.executable, "-c", WHERE, src=base) == 0
    shown(capsys, sys.executable, "as_a_person.py", "card_variant.py", src=base)
    assert shown(capsys, sys.executable, "as_a_person.py", "card_variant.py") == 0
