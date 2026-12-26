import ctypes
import errno
import itertools
import os
import re
import shutil
import signal
import subprocess
import sys
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from unittest import mock

import page
import pytest
from check import git
from check_test import committed, planted

import ritmelli.features
from ritmelli.kernel.command import discover
from ritmelli.kernel.contract import contract
from ritmelli.transports import hosted_test
from ritmelli.transports.hosted import files

pytestmark = pytest.mark.timeout(10)
OPTIONS = ("--version", "1.2.3", "--link", "link/")
OTHERS = ("--version", "12.34.56", "--link", "A b/")
TOP = ["1.2.3", "LICENSE", "SOURCE.txt", "index.html"]
STOPS = (OSError, ValueError, KeyboardInterrupt)
THERE = ("full", "full/a", "empty", "empty/missing/..")
NOWHERE = ("new/far/deep", "full/a/new")
ODD = ("v1.2.3", "1.2.3/4", "1.2", "1.2.3.4", "1-2-3", "1.2.3-b")
REFUSED = (
    *((f"{name!r} already exists", [name, *OPTIONS]) for name in THERE),
    *((f"{name!r} is in a folder that", [name, *OPTIONS]) for name in NOWHERE),
    *((f"{odd!r} is not three", ["new", *OPTIONS, "--version", odd]) for odd in ODD),
    ("'link' does not end in /", ["new", "--version", "1.2.3", "--link", "link"]),
    ("'a/link' does not end in /", ["new", *OPTIONS, "--link", "a/link"]),
    ("--version", ["new", "--link", "link/"]),
    ("--link", ["new", "--version", "1.2.3"]),
)
NEEDS = "no page written: it comes from the commit that this clone is on, and git"
HOSTED = """\
import os
def files(contract, ui, version, link):
    for name in (".git", "src", "ui"): os.rename(f"../tree/{name}", f"../tree/{name} no more")
    held = [path for path in ui.parent.rglob("*") if path.is_file()]
    page = {path.relative_to(ui.parent).as_posix(): path.read_bytes() for path in held}
    return {"index.html": f"{contract} {version} {link}".encode(), **page}
"""
SOURCES = {
    "src/queue/messages.toml": "",
    "src/ritmelli/__init__.py": "",
    "src/ritmelli/features/messages.toml": "",
    "src/ritmelli/kernel/command.py": "def discover(package): return package.__name__",
    "src/ritmelli/kernel/contract.py": "contract = str.upper",
    "src/ritmelli/transports/hosted.py": HOSTED,
}
ATTRIBUTES = {".gitattributes": "* -text", ".git/of_the_person": "*.js export-ignore"}
HIDDEN = "main.js export-ignore\nmessages.toml export-ignore\nLICENSE text eol=crlf\n"
IGNORES = {".gitignore": "__pycache__/\nui/src/contract.d.ts\nui/src/dist/index.html\n"}
IGNORED = ("ui/src/__pycache__/index.html", "ui/src/dist/index.html")
STRAY = ("src/queue/draft.toml", "ui/src/dist/texts.toml", *IGNORED)
CHANGED = ("LICENSE", "ui/index.html", "ui/src/contract.d.ts", *SOURCES, *STRAY)


@pytest.fixture
def ui(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    clone = tmp_path / "clone"
    source = hosted_test.planted(clone)
    git(clone, "init", "-q")
    git(clone, "config", "core.attributesFile", str(clone / ".git/of_the_person"))
    committed(clone, SOURCES | ATTRIBUTES | IGNORES)
    (tmp_path / "empty").mkdir(0o700)
    monkeypatch.setattr(page, "ROOT", clone)
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.chdir(tmp_path)
    handler, umask = signal.getsignal(signal.SIGINT), os.umask(0o002)
    yield source
    os.umask(umask)
    signal.signal(signal.SIGINT, handler)


def whole(ui: Path) -> dict[str, bytes]:
    return files(contract(discover(ritmelli.features)), ui, "1.2.3", "link/")


def held(out: Path) -> dict[str, bytes]:
    found = [path for path in out.rglob("*") if path.is_file()]
    return {path.relative_to(out).as_posix(): path.read_bytes() for path in found}


def folders_and_files() -> dict[Path, tuple[int, int]]:
    found = {path: path.stat() for path in Path().rglob("*")}
    return {path: (stat.st_ino, stat.st_mode) for path, stat in found.items()}


def refusal(argv: list[str]) -> int | str | None:
    before = folders_and_files()
    with pytest.raises(SystemExit) as done:
        page.main(argv)
    assert folders_and_files() == before
    return done.value.code


def test_the_page_is_the_one_of_the_commit_whatever_happens_to_the_files_of_the_clone(
    ui: Path,
) -> None:
    git(ui.parent, "worktree", "add", "-q", "../tree")
    committed(ui.parent, {"ui/src/main.js": "another();"})
    tree = Path("tree").absolute()
    listed = git(tree, "ls-files", "-z", "LICENSE", "src", "ui").split("\0")[:-1]
    of_the_commit = {path: (tree / path).read_bytes() for path in listed}
    of_the_commit["index.html"] = b"RITMELLI.FEATURES 12.34.56 A b/"
    planted(ui.parent, {".git/info/attributes": HIDDEN})
    git(tree, "replace", "HEAD:ui/src/main.js", "HEAD:LICENSE")
    git(tree, "sparse-checkout", "set", "--no-cone", "/*", "!/ui/src/deck/")
    planted(tree, dict.fromkeys(CHANGED, "changed("))
    for path in ("ui/src/main.js", "src/queue/messages.toml"):
        (tree / path).unlink()
    git(tree, "add", "LICENSE", "src", "ui/index.html")
    for tool in ("check.py", "page.py"):
        shutil.copy(Path(__file__).with_name(tool), tree / "src")
    argv = [sys.executable, "-EWerror", "../tree/src/page.py", "../Of a tree", *OTHERS]
    subprocess.run(argv, cwd="empty", check=True, timeout=10)
    assert held(Path("Of a tree")) == of_the_commit
    assert not [*tree.glob("src*/__pycache__")]


def test_a_run_that_fails_leaves_nothing_and_the_next_makes_a_folder_like_any_other(
    ui: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write = Path.write_bytes

    def write_to_a_full_disk(file: Path, content: bytes) -> int:
        if file.name != "en.json":
            return write(file, content)
        raise OSError(errno.ENOSPC, "it failed")

    def fail(step: Callable[..., object], end: BaseException, *args: object) -> None:
        step(*args)
        raise end

    def press_ctrl_c_and_clean(folder: Path, ignore_errors: bool) -> None:
        signal.raise_signal(signal.SIGINT)
        shutil.rmtree(folder, ignore_errors)

    planted(Path("site"), {"other/file": ""})
    before = folders_and_files()
    stop = KeyboardInterrupt("it failed")
    refuse = mock.Mock(side_effect=PermissionError(errno.EACCES, "it failed"))
    failures = (
        (Path, "write_bytes", write_to_a_full_disk),
        (os, "mkdir", mock.Mock(side_effect=stop)),
        (os, "mkdir", partial(fail, os.mkdir, stop)),
        (page, "built", partial(fail, page.built, ValueError("it failed"))),
        (page, "moved", refuse),
    )
    outs = ("site/new", "empty/deep")
    for out, failure in itertools.product(outs, failures):
        with monkeypatch.context() as broken, pytest.raises(STOPS, match="it failed"):
            broken.setattr(*failure)
            page.main([out, *OPTIONS])
        assert folders_and_files() == before
    assert refuse.call_args.args[0].match(f"{Path.cwd()}/empty/ritmelli-page-*/page")
    with mock.patch.object(signal, "signal", side_effect=stop), pytest.raises(STOPS):
        page.main(["site/new", *OPTIONS])
    monkeypatch.setattr(page, "rmtree", press_ctrl_c_and_clean)
    page.main(["empty/deep", *OPTIONS])
    assert [held(Path(out)) for out in outs] == [whole(ui)] * 2
    assert [sorted(os.listdir(out)) for out in outs] == [TOP] * 2
    assert os.listdir("empty") + sorted(os.listdir("site")) == ["deep", "new", "other"]
    assert len({(p.is_dir(), p.stat().st_mode) for p in Path("site").rglob("*")}) == 2


def test_a_run_leaves_the_page_or_the_folder_that_came_meanwhile_as_it_is(
    ui: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def after_another_run(*given: object) -> object:
        broken.undo()
        if out == "new":
            os.mkdir(out, 0o700)
        else:
            page.main([out, *OPTIONS])
        came.update(folders_and_files())
        if out == "stopped":
            raise KeyboardInterrupt
        return step(*given)

    came: dict[Path, tuple[int, int]] = {}
    built, move = (page, "built"), (page, "moved")
    outs = (("before", built), ("meanwhile", move), ("stopped", move), ("new", move))
    for out, at in outs:
        step = getattr(*at)
        with monkeypatch.context() as broken, pytest.raises(STOPS):
            broken.setattr(*at, after_another_run)
            page.main([out, *OTHERS])
        assert held(Path(out)) == ({} if out == "new" else whole(ui))
        assert folders_and_files()[Path(out)] == came[Path(out)]
    there = ["before", "clone", "empty", "meanwhile", "new", "stopped"]
    assert sorted(os.listdir()) == there


def test_it_refuses_a_folder_a_version_or_a_link_that_it_cannot_use_and_no_commit(
    ui: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    planted(Path("full"), {"a": "a"})
    for text, argv in REFUSED:
        assert refusal(argv) == 2
        assert text in capsys.readouterr().err.splitlines()[-1]
    with mock.patch.dict(os.environ, {"PATH": ""}):
        told = [refusal(["new", *OPTIONS])]
    (ui.parent / ".git").rename("aside")
    told.append(refusal(["new", *OPTIONS]))
    git(Path(), "init", "-q")
    committed(Path(), {})
    told.append(refusal(["new", *OPTIONS]))
    git(ui.parent, "init", "-q")
    told.append(refusal(["new", *OPTIONS]))
    assert told == [f"{NEEDS} is not on this PC", *[f"{NEEDS} gives none"] * 3]


def test_a_commit_that_git_cannot_give_whole_or_in_time_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    git(tmp_path, "init", "-q")
    committed(tmp_path, {"LICENSE": "", "src/a.py": "", "ui/src/main.js": "start();"})
    last = git(tmp_path, "rev-parse", "HEAD:ui/src/main.js").strip()
    kept = tmp_path / ".git/objects" / last[:2] / last[2:]
    kept.chmod(0o600)
    for harm in (lambda: kept.write_bytes(kept.read_bytes()[:-1]), kept.unlink):
        harm()
        with pytest.raises(SystemExit, match=f"^{NEEDS} does not have every file of"):
            page.committed(tmp_path)
    monkeypatch.setattr("check.GIT_TIMEOUT", 0.0)
    with pytest.raises(subprocess.TimeoutExpired, match="cat-file"):
        page.committed(tmp_path)


def test_the_move_asks_linux_to_replace_nothing_and_a_refusal_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    libc = mock.Mock()
    libc.return_value.renameat2.side_effect = (0, -1)
    monkeypatch.setattr(ctypes, "CDLL", libc)
    monkeypatch.setattr(sys, "platform", "linux")
    page.moved(Path("page"), Path("new"))
    ctypes.set_errno(errno.EINVAL)
    told = f"[Errno {errno.EINVAL}] {os.strerror(errno.EINVAL)}: 'new'"
    with pytest.raises(OSError, match=f"^{re.escape(told)}$"):
        page.moved(Path("page"), Path("new"))
    asked = mock.call().renameat2(-100, b"page", -100, b"new", 1)
    assert libc.mock_calls == [mock.call(None, use_errno=True), asked] * 2
