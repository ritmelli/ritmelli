import errno
import itertools
import os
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
    ("--pictures", ["new", *OPTIONS, "--pictures"]),
    *(
        (
            f"{bad!r} is not https://FROM/=TO/, with no space in it and no = in FROM",
            ["new", *OPTIONS, "--pictures", bad],
        )
        for bad in (
            "http://i.ytimg.com/=pictures/",
            "https://i.ytimg.com=pictures/",
            "https://i.ytimg.com/=pictures",
            "https://i.ytimg.com/=pictures/video",
            "https://i.ytimg.com/=",
            "https://i.ytimg.com/",
            "https://i.ytimg .com/=pictures/",
            "https://i.ytimg\t.com/=pictures/",
            "https://i.ytimg.com/=my\tpictures/",
            "https://i.ytimg.com/a=b/=pictures/",
        )
    ),
)
HOSTED = """\
import os
def files(contract, ui, version, link, pictures):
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
        (os, "rename", refuse),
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


def test_the_pairs_of_the_pictures_reach_the_page_in_the_order_given(ui: Path) -> None:
    pairs = (
        "https://i.ytimg.com/=pictures/video/",
        "https://lh3.googleusercontent.com/=pictures/album/",
        "https://a.example/b/=/c=d/",
        "https://b.example/C1/=D=e2/",
        "https://c.example/=/",
    )
    given = [word for pair in pairs for word in ("--pictures", pair)]
    page.main([*OPTIONS, *given, "new"])
    mark = '<meta name="ritmelli-pictures" content="{} {} {} {} {}">'.format(*pairs)
    assert mark in Path("new/index.html").read_text("utf-8").splitlines()


def test_a_run_leaves_the_page_that_another_one_wrote_meanwhile_as_it_is(
    ui: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def after_another_run(*given: object) -> object:
        broken.undo()
        page.main([out, *OPTIONS])
        if out == "stopped":
            raise KeyboardInterrupt
        return step(*given)

    built, move = (page, "built"), (os, "rename")
    for out, at in (("before", built), ("meanwhile", move), ("stopped", move)):
        step = getattr(*at)
        with monkeypatch.context() as broken, pytest.raises(STOPS):
            broken.setattr(*at, after_another_run)
            page.main([out, *OTHERS])
        assert held(Path(out)) == whole(ui)
    assert sorted(os.listdir()) == ["before", "clone", "empty", "meanwhile", "stopped"]


def test_it_refuses_a_folder_a_version_a_link_or_a_pair_it_cannot_use_and_no_commit(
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
    needs = "no page written: it comes from the commit that this clone is on, and git"
    assert told == [f"{needs} is not on this PC", *[f"{needs} gives none"] * 3]
