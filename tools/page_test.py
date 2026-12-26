import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

import page
import pytest
from check_test import committed, git, planted

from ritmelli.transports import hosted_test

pytestmark = pytest.mark.timeout(10)
OPTIONS = ("--version", "1.2.3", "--link", "link/")
HOSTED = """\
import os
def files(contract, ui, version, link):
    for name in (".git", "src", "ui"): os.rename(name, f"{name} no more")
    held = [path for path in ui.parent.rglob("*") if path.is_file()]
    page = {path.relative_to(ui.parent).as_posix(): path.read_bytes() for path in held}
    beside = f"{ui.is_absolute()} {ui.parents[2].name}/{ui.parents[1].name[:14]}"
    return {"index.html": f"{contract} {version} {link} {beside}".encode(), **page}
"""
SOURCES = {
    "src/ritmelli/__init__.py": "",
    "src/ritmelli/features/messages.toml": "",
    "src/ritmelli/kernel/command.py": "def discover(package): return package.__name__",
    "src/ritmelli/kernel/contract.py": "contract = str.upper",
    "src/ritmelli/transports/hosted.py": HOSTED,
}
SETTINGS = {".gitattributes": "* -text", ".gitignore": "__pycache__/\ndist/\n*.d.ts"}
STRAY = ("src/a.toml", "ui/src/texts.toml", "ui/src/dist/a.js", "ui/src/__pycache__/a")
CHANGED = ("LICENSE", "ui/index.html", "ui/src/deck/texts.toml", *SOURCES, *STRAY)
REFUSED = (
    ("'full' already exists", ["full", *OPTIONS]),
    ("'full/a' already exists", ["full/a", *OPTIONS]),
    ("'empty' already exists", ["empty", *OPTIONS]),
    ("'empty/missing/..' already exists", ["empty/missing/..", *OPTIONS]),
    ("'new/far/deep' is in a folder that does not", ["new/far/deep", *OPTIONS]),
    ("'full/a/new' is in a folder that does not", ["full/a/new", *OPTIONS]),
    ("'v1.2.3' is not three", ["new", "--version", "v1.2.3", "--link", "link/"]),
    ("'1.2' is not three", ["new", "--version", "1.2", "--link", "link/"]),
    ("'1.2.3/4' is not three", ["new", "--version", "1.2.3/4", "--link", "link/"]),
    ("'link' does not end in /", ["new", "--version", "1.2.3", "--link", "link"]),
    ("required: --version", ["new", "--link", "link/"]),
    ("required: --link", ["new", "--version", "1.2.3"]),
)
NAMES = ("index.html", "LICENSE", "SOURCE.txt", "1.2.3/a/b.js", "1.2.3/texts/en.json")
PAGE = {name: name.encode() + b"\xff\x00" for name in NAMES}
ANOTHER = {"index.html": b"another", "12.34.56/src/main.js": b""}


@pytest.fixture
def clone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.chdir(tmp_path)
    tmp_path.chmod(0o2750)
    handler, umask = signal.getsignal(signal.SIGINT), os.umask(0o002)
    root = hosted_test.planted(tmp_path / "clone").parent
    git(root, "init", "-q")
    git(root, "config", "core.attributesFile", str(root / ".git/of_the_person"))
    planted(root, {".git/of_the_person": "*.js export-ignore\n"})
    committed(root, SOURCES | SETTINGS)
    monkeypatch.setattr(page, "ROOT", root)
    monkeypatch.setattr(page, "built", mock.Mock(return_value=PAGE))
    yield root
    os.umask(umask)
    signal.signal(signal.SIGINT, handler)


def held(out: str) -> dict[str, bytes]:
    found = [path for path in Path(out).rglob("*") if path.is_file()]
    return {path.relative_to(out).as_posix(): path.read_bytes() for path in found}


def folders_and_files() -> dict[Path, tuple[int, int]]:
    found = {path: path.stat() for path in Path().rglob("*")}
    return {path: (stat.st_ino, stat.st_mode) for path, stat in found.items()}


def failed(*argv: str) -> str:
    before = folders_and_files()
    with pytest.raises((SystemExit, OSError, ValueError, KeyboardInterrupt)) as done:
        page.main([*argv])
    assert folders_and_files() == before
    return str(done.value)


def test_the_page_is_the_one_of_the_commit_in_a_folder_like_one_made_by_hand(
    clone: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    git(clone, "worktree", "add", "-q", "../tree")
    app = "RITMELLI.FEATURES 1.2.3 link/ True site/ritmelli-page-"
    whole = held("tree") | {"index.html": app.encode()}
    del whole[".git"], whole[".gitignore"], whole[".gitattributes"]
    planted(Path(), {"site/by_hand/file": ""})
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    for root in (clone.with_name("tree"), clone):
        git(root, "sparse-checkout", "set", "--no-cone", "/*", "!/ui/src/deck/")
        (root / "ui/src/main.js").unlink()
        planted(root, dict.fromkeys(CHANGED, "changed("))
        git(root, "add", "LICENSE", "src", "ui/index.html")
        script = shutil.copy(Path(__file__).with_name("page.py"), root / "src")
        argv = [sys.executable, script, f"../site/{root.name}", *OPTIONS]
        subprocess.run(argv, cwd=root, check=True, timeout=10)
        assert held(f"site/{root.name}") == whole
    modes = {(path.is_file(), path.stat().st_mode) for path in Path("site").rglob("*")}
    assert len(modes) == 2


def test_a_run_that_fails_or_that_a_ctrl_c_stops_at_any_step_leaves_nothing_of_its_own(
    clone: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mkdir, write = os.mkdir, Path.write_bytes

    def mkdir_and_fail(folder: Path, mode: int) -> None:
        mkdir(folder, mode)
        raise error

    def write_a_part_and_fail(file: Path, content: bytes) -> None:
        write(file, content[:1])
        raise error

    def press_ctrl_c_and_clean(folder: Path, ignore_errors: bool) -> None:
        signal.raise_signal(signal.SIGINT)
        shutil.rmtree(folder, ignore_errors)

    for kind in (OSError, ValueError, KeyboardInterrupt):
        error = kind("it failed")
        fail = mock.Mock(side_effect=error)
        for step in (
            (os, "mkdir", fail),
            (os, "mkdir", mkdir_and_fail),
            (page, "built", fail),
            (Path, "write_bytes", write_a_part_and_fail),
            (os, "rename", fail),
        ):
            with mock.patch.object(*step):
                assert failed("new", *OPTIONS) == "it failed"
    fail = mock.Mock(side_effect=KeyboardInterrupt)
    with mock.patch.object(signal, "signal", fail), pytest.raises(KeyboardInterrupt):
        page.main(["stopped", *OPTIONS])
    monkeypatch.setattr(page, "rmtree", press_ctrl_c_and_clean)
    page.main(["new", *OPTIONS])
    assert [held("new"), held("stopped")] == [PAGE] * 2
    assert sorted(os.listdir()) == ["clone", "new", "stopped"]


def test_a_run_leaves_the_page_that_another_one_wrote_meanwhile_as_it_is(
    clone: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rename, seen = os.rename, dict[Path, tuple[int, int]]()

    def rename_after_another_run(old: Path, new: Path) -> None:
        monkeypatch.setattr(os, "rename", rename)
        monkeypatch.setattr(page, "built", mock.Mock(return_value=ANOTHER))
        page.main([str(new), *OPTIONS])
        seen.update(folders_and_files())
        if new.name == "stopped":
            raise KeyboardInterrupt
        rename(old, new)

    for out in ("new", "stopped"):
        monkeypatch.setattr(os, "rename", rename_after_another_run)
        with pytest.raises((OSError, KeyboardInterrupt)):
            page.main([out, *OPTIONS])
        theirs = {p: seen[p] for p in seen if "ritmelli-page-" not in p.parts[0]}
        assert (folders_and_files(), held(out)) == (theirs, ANOTHER)


def test_it_says_in_one_line_what_it_cannot_use_or_read_and_writes_nothing(
    clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    Path("empty").mkdir()
    planted(Path(), {"full/a": "a"})
    refused: list[tuple[str, bool]] = []
    for text, argv in REFUSED:
        code = failed(*argv)
        refused.append((code, text in capsys.readouterr().err.splitlines()[-1]))
    assert refused == [("2", True)] * len(REFUSED)
    with mock.patch.dict(os.environ, {"PATH": ""}):
        told = [failed("new", *OPTIONS)]
    (clone / ".git").rename("aside")
    told.append(failed("new", *OPTIONS))
    git(Path(), "init", "-q")
    committed(Path(), {})
    told.append(failed("new", *OPTIONS))
    git(clone, "init", "-q")
    told.append(failed("new", *OPTIONS))
    needs = "no page written: it comes from the commit that this clone is on, and git"
    assert told.pop(0) == f"{needs} is not on this PC"
    assert [line.startswith(f"{needs} gives none: ") for line in told] == [True] * 3
    assert "\n" not in "".join(told)
