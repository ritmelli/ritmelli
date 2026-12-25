import runpy
import sys
from pathlib import Path

import page
import pytest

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


def test_it_writes_each_file_of_the_page_to_a_new_or_an_empty_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ui = planted(tmp_path / "clone")
    monkeypatch.setattr(screen, "ui_folder", lambda: ui)
    (tmp_path / "empty").mkdir()
    written: list[dict[str, bytes]] = []
    for name in ("new/deep", "empty"):
        out = tmp_path / name
        monkeypatch.setattr(sys, "argv", [str(TOOL), str(out), *OPTIONS])
        runpy.run_path(str(TOOL), run_name="__main__")
        found = [path for path in out.rglob("*") if path.is_file()]
        written.append({p.relative_to(out).as_posix(): p.read_bytes() for p in found})
    built = contract(discover(ritmelli.features))
    assert written == [files(built, ui, "1.2.3", "link/")] * 2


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
    assert sorted(path.name for path in tmp_path.rglob("*")) == ["a", "full"]


def test_an_index_it_cannot_change_leaves_nothing_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ui = planted(tmp_path)
    (ui / "index.html").write_bytes(b"<header></header>\n")
    monkeypatch.setattr(page, "ui_folder", lambda: ui)
    with pytest.raises(ValueError, match=r"^index\.html has no "):
        page.main([str(tmp_path / "new"), *OPTIONS])
    assert not (tmp_path / "new").exists()
