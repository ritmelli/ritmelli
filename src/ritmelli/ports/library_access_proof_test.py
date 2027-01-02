import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
BASE = "3d55afb7befcd7964344cc44a3f9efbfce086c31"
WHERE = "import ritmelli.storage.shelf.run as run; print(run.__file__)"


def shown(capsys: pytest.CaptureFixture[str], *argv: str, src: Path = ROOT) -> tuple[int, str]:
    before = set(os.listdir(tempfile.gettempdir()))
    done = subprocess.run(
        argv,
        cwd=src,
        env={**os.environ, "PYTHONPATH": str(src / "src"), "PYTHONIOENCODING": "utf-8"},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    said = done.stdout.decode("utf-8", "replace")
    left = sorted(set(os.listdir(tempfile.gettempdir())) - before)
    with capsys.disabled():
        print(f"\nPROOF $ {' '.join(argv)}")
        for line in said.splitlines():
            print(f"PROOF {line}")
        print(f"PROOF exit={done.returncode}, left in the temporary folder: {left}")
    return done.returncode, said


@pytest.mark.timeout(120)
def test_the_tree_is_the_head_of_the_pr_plus_the_proof(capsys: pytest.CaptureFixture[str]) -> None:
    assert shown(capsys, "git", "rev-parse", "HEAD^1")[0] == 0
    assert shown(capsys, "git", "diff", "--stat", "HEAD^1")[0] == 0
    assert shown(capsys, "git", "hash-object", "card.py")[0] == 0
    assert shown(capsys, sys.executable, "-VV")[0] == 0
    assert shown(capsys, sys.executable, "-c", WHERE)[0] == 0


@pytest.mark.timeout(240)
def test_the_card_on_the_head(capsys: pytest.CaptureFixture[str]) -> None:
    code, said = shown(capsys, sys.executable, "card.py")
    assert code == 0
    assert "6 cases, 0 failed" in said


@pytest.mark.timeout(240)
def test_the_card_with_the_code_of_the_merge_base(capsys: pytest.CaptureFixture[str]) -> None:
    base = Path(os.environ["RUNNER_TEMP"]) / "base"
    assert shown(capsys, "git", "fetch", "--depth=1", "origin", BASE)[0] == 0
    assert shown(capsys, "git", "worktree", "add", "--detach", str(base), BASE)[0] == 0
    (base / "card.py").write_bytes((ROOT / "card.py").read_bytes())
    assert shown(capsys, sys.executable, "-c", WHERE, src=base)[0] == 0
    code, said = shown(capsys, sys.executable, "card.py", src=base)
    assert code == 1
    assert "6 cases, 5 failed" in said


@pytest.mark.timeout(240)
def test_a_refusal_that_does_not_happen_fails_every_case(capsys: pytest.CaptureFixture[str]) -> None:
    code, said = shown(capsys, sys.executable, "card_keeps_privileges.py")
    assert code == 1
    assert "6 cases, 6 failed" in said


@pytest.mark.timeout(240)
def test_the_refusal_holds_to_the_end_of_each_case(capsys: pytest.CaptureFixture[str]) -> None:
    code, said = shown(capsys, sys.executable, "card_looks_again.py")
    assert code == 0
    assert said.count("still refused at the end") == 6
