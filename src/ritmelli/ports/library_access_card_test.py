import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
BASE = "3d55afb7befcd7964344cc44a3f9efbfce086c31"
WHERE = "import ritmelli.storage.shelf.run as run; print(run.__file__)"
REMOVAL = "    api.AdjustTokenPrivileges("
RIGHTS = "(OI)(CI)(RD,X,RA,REA)"
LOAD = "        notes = start.load((), app.folder).notes\n"
PRINT = '    print(f"     is_dir()'


def shown(capsys: pytest.CaptureFixture[str], *argv: str, src: Path = ROOT) -> tuple[int, str]:
    def made() -> set[str]:
        return {name for name in os.listdir(tempfile.gettempdir()) if name.startswith("tmp")}

    before = made()
    done = subprocess.run(
        argv,
        cwd=src,
        env={**os.environ, "PYTHONPATH": str(src / "src")},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    text = done.stdout.decode("utf-8", "replace")
    with capsys.disabled():
        print(f"\nPROOF $ {' '.join(argv)}")
        for line in text.splitlines():
            print(f"PROOF {line}")
        print(f"PROOF exit={done.returncode}, temporary folders left: {sorted(made() - before)}")
    return done.returncode, text


def planted(name: str, old: str, new: str) -> str:
    text = (ROOT / "card.py").read_text("utf-8")
    assert text.count(old) == 1
    path = Path(os.environ["RUNNER_TEMP"]) / f"card_{name}.py"
    path.write_text(text.replace(old, new), "utf-8")
    return str(path)


@pytest.mark.timeout(200)
def test_the_tree_is_the_head_of_the_pr_plus_the_card(capsys: pytest.CaptureFixture[str]) -> None:
    for argv in (
        ("git", "rev-parse", "HEAD^1"),
        ("git", "diff", "--stat", "HEAD^1"),
        ("git", "hash-object", "card.py"),
        ("whoami", "/priv"),
        (sys.executable, "-VV"),
        (sys.executable, "-c", WHERE),
    ):
        assert shown(capsys, *argv)[0] == 0


@pytest.mark.timeout(200)
def test_the_card_on_the_head(capsys: pytest.CaptureFixture[str]) -> None:
    code, text = shown(capsys, sys.executable, "card.py")
    assert (code, text.count("PASS "), text.count("FAIL ")) == (0, 6, 0)


@pytest.mark.timeout(200)
def test_the_card_on_the_merge_base(capsys: pytest.CaptureFixture[str]) -> None:
    base = Path(os.environ["RUNNER_TEMP"]) / "base"
    assert shown(capsys, "git", "fetch", "--depth=1", "origin", BASE)[0] == 0
    assert shown(capsys, "git", "worktree", "add", "--detach", str(base), BASE)[0] == 0
    (base / "card.py").write_bytes((ROOT / "card.py").read_bytes())
    assert shown(capsys, sys.executable, "-c", WHERE, src=base)[0] == 0
    code, text = shown(capsys, sys.executable, "card.py", src=base)
    assert (code, text.count("PASS "), text.count("FAIL ")) == (1, 1, 5)
    assert text.count("PermissionError came out") == 2


@pytest.mark.timeout(200)
def test_with_the_privileges_kept_every_case_fails(capsys: pytest.CaptureFixture[str]) -> None:
    card = planted("kept", REMOVAL, "    0 and api.AdjustTokenPrivileges(")
    code, text = shown(capsys, sys.executable, card)
    assert (code, text.count("PASS "), text.count("FAIL ")) == (1, 0, 6)


@pytest.mark.timeout(200)
def test_a_look_that_is_not_refused_fails_the_first_case(capsys: pytest.CaptureFixture[str]) -> None:
    card = planted("look", RIGHTS, "(OI)(CI)(RD)")
    code, text = shown(capsys, sys.executable, card)
    assert code == 1
    assert "FAIL 1. no access to the folder" in text


@pytest.mark.timeout(200)
def test_an_error_of_another_kind_still_gives_the_access_back(capsys: pytest.CaptureFixture[str]) -> None:
    card = planted("error", LOAD, '        raise RuntimeError("planted")\n')
    code, text = shown(capsys, sys.executable, card)
    assert code == 1
    assert "RuntimeError: planted" in text
    assert "PermissionError" not in text


@pytest.mark.timeout(200)
def test_what_the_notes_say(capsys: pytest.CaptureFixture[str]) -> None:
    card = planted("notes", PRINT, "    print(ascii(text), ascii(str(app.folder.parent)))\n" + PRINT)
    assert shown(capsys, sys.executable, card)[0] == 0
