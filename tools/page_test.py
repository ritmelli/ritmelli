import errno
import itertools
import os
import runpy
import sys
from collections.abc import Iterator
from functools import partial
from pathlib import Path

import page
import pytest
from check import git

import ritmelli.features
from ritmelli.kernel.command import discover
from ritmelli.kernel.contract import contract
from ritmelli.transports import screen
from ritmelli.transports.hosted import files
from ritmelli.transports.hosted_test import planted

TOOL = Path(__file__).with_name("page.py")
OPTIONS = ("--version", "1.2.3", "--link", "link/")
TOP = ["1.2.3", "LICENSE", "SOURCE.txt", "index.html"]
REFUSED = (
    ("'full' is not an empty folder", ["full", *OPTIONS]),
    ("'full/a' is not an empty folder", ["full/a", *OPTIONS]),
    ("'v1.2.3'", ["new", "--version", "v1.2.3", "--link", "link/"]),
    ("'link' does not end in /", ["new", "--version", "1.2.3", "--link", "link"]),
    ("--version", ["new", "--link", "link/"]),
    ("--link", ["new", "--version", "1.2.3"]),
    ("--pictures", ["new", *OPTIONS, "--pictures"]),
    *(
        (f"{bad!r} is not https://FROM/=TO/", ["new", *OPTIONS, "--pictures", bad])
        for bad in (
            "http://i.ytimg.com/=pictures/",
            "https://i.ytimg.com=pictures/",
            "https://i.ytimg.com/=pictures",
            "https://i.ytimg.com/=",
            "https://i.ytimg.com/",
            "https://i.ytimg .com/=pictures/",
            "https://i.ytimg.com/=my\tpictures/",
            "https://i.ytimg.com/a=b/=pictures/",
        )
    ),
)


@pytest.fixture
def ui(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    clone = tmp_path / "clone"
    source = planted(clone)
    (clone / "src/queue/__pycache__").mkdir(parents=True)
    for name in ("messages.toml", "__pycache__/state.pyc"):
        (clone / "src/queue" / name).write_bytes(b"")
    (clone / ".gitignore").write_bytes(b"__pycache__/\nui/src/contract.d.ts\n")
    git(clone, "init", "-q")
    git(clone, "add", "ui", "src")
    (tmp_path / "empty").mkdir(0o700)
    for module in (screen, page):
        monkeypatch.setattr(module, "ui_folder", lambda: source)
    monkeypatch.chdir(tmp_path)
    return source


def whole(ui: Path) -> dict[str, bytes]:
    return files(contract(discover(ritmelli.features)), ui, "1.2.3", "link/")


def held(out: Path) -> dict[str, bytes]:
    found = [path for path in out.rglob("*") if path.is_file()]
    return {path.relative_to(out).as_posix(): path.read_bytes() for path in found}


def folders_and_files() -> dict[Path, tuple[int, int]]:
    found = {path: path.stat() for path in Path().rglob("*")}
    return {path: (stat.st_ino, stat.st_mode) for path, stat in found.items()}


def rename_all_but(name: str, old: Path, new: Path) -> None:
    if new.name == name:
        raise PermissionError(errno.EACCES, "it failed")
    os.replace(old, new)


def rename_until_served(old: Path, new: Path) -> None:
    os.replace(old, new)
    served = os.listdir(os.path.commonpath([old, new]))
    if "index.html" in served:
        assert {*TOP} <= {*served}
        raise KeyboardInterrupt("it failed")


@pytest.mark.timeout(10)
def test_it_writes_each_file_of_the_page_to_a_new_or_an_empty_folder(
    ui: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = folders_and_files()
    outs = [Path("new/far/deep"), Path("empty")]
    for text, out in zip(("new/far/deep", "empty/missing/.."), outs, strict=True):
        assert page.folder(text) == out.absolute()
        monkeypatch.setattr(sys, "argv", [str(TOOL), text, *OPTIONS])
        runpy.run_path(str(TOOL), run_name="__main__")
    assert [held(out) for out in outs] == [whole(ui)] * 2
    assert [sorted(os.listdir(out)) for out in outs] == [TOP] * 2
    assert folders_and_files()[outs[1]] == before[outs[1]]


@pytest.mark.timeout(10)
def test_a_source_that_git_ignores_or_that_is_missing_is_named_and_nothing_is_written(
    ui: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scandir = os.scandir

    def list_no_deck(folder: Path) -> Iterator[os.DirEntry[str]]:
        if folder.name == "deck":
            raise PermissionError(folder)
        return scandir(folder)

    def named() -> list[str]:
        with pytest.raises(SystemExit) as done:
            page.main(["new", *OPTIONS])
        assert not Path("new").exists()
        return str(done.value).splitlines()[1:]

    monkeypatch.chdir(ui.parent)
    lost = "tracked by git but not found: "
    for old, new in (
        ("ui/src/main.js", "ui/src/__pycache__/index.html"),
        ("ui/src/deck/texts.toml", "ui/src/dist/texts.toml"),
        ("src/queue/messages.toml", "src/queue/draft.toml"),
    ):
        Path(new).parent.mkdir(exist_ok=True)
        Path(old).rename(new)
        assert named() == [lost + old, f"not tracked by git: {new}"]
        Path(new).rename(old)
    monkeypatch.setattr(os, "scandir", list_no_deck)
    assert named() == [lost + "ui/src/deck/face.woff2", lost + "ui/src/deck/texts.toml"]


@pytest.mark.timeout(10)
def test_a_run_that_fails_midway_leaves_the_folder_as_it_was_and_the_next_one_fills_it(
    ui: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = folders_and_files()
    write, mkdir = Path.write_bytes, os.mkdir

    def write_to_a_full_disk(file: Path, content: bytes) -> int:
        if file.name != "en.json":
            return write(file, content)
        raise OSError(errno.ENOSPC, "it failed")

    def stop_after_the_folder_new(folder: Path, mode: int) -> None:
        if folder.name != "new" and folder.parent.exists():
            raise KeyboardInterrupt("it failed")
        mkdir(folder, mode)

    def stop_after_the_last_removal(folder: Path) -> None:
        os.rmdir(folder)
        if "index.html" in os.listdir(folder.parent):
            raise KeyboardInterrupt("it failed")

    failures = (
        (Path, "write_bytes", write_to_a_full_disk),
        (os, "mkdir", stop_after_the_folder_new),
        (os, "rename", rename_until_served),
        (Path, "rmdir", stop_after_the_last_removal),
        *((os, "rename", partial(rename_all_but, name)) for name in TOP),
    )
    stops = (OSError, KeyboardInterrupt)
    outs = ("new/deep", "empty")
    for out, failure in itertools.product(outs, failures):
        with monkeypatch.context() as broken, pytest.raises(stops, match="it failed"):
            broken.setattr(*failure)
            page.main([out, *OPTIONS])
        assert folders_and_files() == before
    for out in outs:
        page.main([out, *OPTIONS])
        assert held(Path(out)) == whole(ui)


@pytest.mark.timeout(10)
def test_the_pairs_of_the_pictures_reach_the_page_in_the_order_given(ui: Path) -> None:
    pairs = (
        "https://i.ytimg.com/=pictures/video/",
        "https://lh3.googleusercontent.com/=pictures/album/",
        "https://a.example/b/=/c=d/",
    )
    page.main(["new", *OPTIONS, "--pictures", *pairs])
    mark = '<meta name="ritmelli-pictures" content="{} {} {}">'.format(*pairs)
    assert mark in Path("new/index.html").read_text("utf-8").splitlines()


def test_it_refuses_a_folder_a_version_a_link_or_a_pair_that_it_cannot_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("full").mkdir()
    Path("full/a").write_bytes(b"a")
    refused: list[tuple[int | str | None, bool]] = []
    for text, argv in REFUSED:
        with pytest.raises(SystemExit) as done:
            page.main(argv)
        last = capsys.readouterr().err.splitlines()[-1]
        refused.append((done.value.code, text in last))
    assert refused == [(2, True)] * len(REFUSED)
