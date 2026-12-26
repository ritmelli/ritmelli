import errno
import itertools
import os
import runpy
import sys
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
REFUSED = (
    ("'full' is not an empty folder", ["full", *OPTIONS]),
    ("'full/a' is not an empty folder", ["full/a", *OPTIONS]),
    ("'v1.2.3'", ["new", "--version", "v1.2.3", "--link", "link/"]),
    ("'link' does not end in /", ["new", "--version", "1.2.3", "--link", "link"]),
    ("--version", ["new", "--link", "link/"]),
    ("--link", ["new", "--version", "1.2.3"]),
)


@pytest.fixture
def ui(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    clone = tmp_path / "clone"
    source = planted(clone)
    (clone / ".gitignore").write_bytes(b"dist/\nui/src/contract.d.ts\n")
    git(clone, "init", "-q")
    git(clone, "add", "ui")
    (tmp_path / "empty").mkdir()
    for module in (screen, page):
        monkeypatch.setattr(module, "ui_folder", lambda: source)
    monkeypatch.chdir(tmp_path)
    return source


def whole(ui: Path) -> dict[str, bytes]:
    return files(contract(discover(ritmelli.features)), ui, "1.2.3", "link/")


def held(out: Path) -> dict[str, bytes]:
    found = [path for path in out.rglob("*") if path.is_file()]
    return {path.relative_to(out).as_posix(): path.read_bytes() for path in found}


@pytest.mark.timeout(10)
def test_it_writes_each_file_of_the_page_to_a_new_or_an_empty_folder(
    ui: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rename = os.rename

    def rename_as_windows_does(old: Path, new: Path) -> None:
        if new.exists():
            raise FileExistsError(new)
        rename(old, new)

    monkeypatch.setattr(os, "rename", rename_as_windows_does)
    for text in ("new/far/deep", "empty/missing/.."):
        monkeypatch.setattr(sys, "argv", [str(TOOL), text, *OPTIONS])
        runpy.run_path(str(TOOL), run_name="__main__")
    outs = [Path("new/far/deep"), Path("empty")]
    assert [held(out) for out in outs] == [whole(ui)] * 2
    assert [out.stat().st_mode for out in outs] == [ui.stat().st_mode] * 2
    assert not Path("empty/missing").exists()


@pytest.mark.timeout(10)
def test_a_file_that_git_ignores_among_the_sources_is_named_and_nothing_is_written(
    ui: Path,
) -> None:
    (ui / "src/dist").mkdir()
    (ui / "src/dist/index.html").write_bytes(b"an old page\n")
    with pytest.raises(SystemExit) as done:
        page.main(["new", *OPTIONS])
    assert str(done.value).splitlines()[1:] == ["ui/src/dist/index.html"]
    assert not Path("new").exists()


@pytest.mark.timeout(10)
def test_a_run_that_fails_midway_leaves_the_folder_as_it_was_and_the_next_one_fills_it(
    ui: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = sorted(Path().rglob("*"))
    write = Path.write_bytes

    def write_to_a_full_disk(file: Path, content: bytes) -> int:
        if file.name != "en.json":
            return write(file, content)
        write(file, content[:1])
        raise OSError(errno.ENOSPC, "it failed")

    def rename_a_folder_in_use(old: Path, new: Path) -> None:
        raise PermissionError(errno.EACCES, "it failed", old, None, new)

    failures = (
        (Path, "write_bytes", write_to_a_full_disk),
        (os, "rename", rename_a_folder_in_use),
    )
    outs = ("new/deep", "empty")
    for out, failure in itertools.product(outs, failures):
        with monkeypatch.context() as broken, pytest.raises(OSError, match="it failed"):
            broken.setattr(*failure)
            page.main([out, *OPTIONS])
        assert sorted(Path().rglob("*")) == before
    for out in outs:
        page.main([out, *OPTIONS])
        assert held(Path(out)) == whole(ui)


def test_it_refuses_a_folder_a_version_or_a_link_that_it_cannot_use(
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
