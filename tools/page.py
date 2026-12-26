"""Writes the page of the app to a folder that a web server can serve as it is:

    uv run python tools/page.py FOLDER --version 1.2.3 --link link/

FOLDER is new or empty, and a run that fails leaves it so. A file of ui/src that git
does not track stops the run, but for the types of the contract, which the page leaves
out. The version is the one of the tag that this clone is on, which SOURCE.txt points
to. The link is the address, from that of the page, under which the page will reach the
app, so it ends in /."""

import argparse
import sys
from pathlib import Path
from shutil import rmtree
from uuid import uuid4

from check import git

import ritmelli.features
from ritmelli.kernel.command import discover
from ritmelli.kernel.contract import contract
from ritmelli.transports.hosted import files
from ritmelli.transports.screen import ui_folder
from ritmelli.update.manifest import parse_version

CONTRACT_TYPES = "ui/src/contract.d.ts"


def folder(text: str) -> Path:
    path = Path(text).resolve()
    if path.exists() and (path.is_file() or any(path.iterdir())):
        raise argparse.ArgumentTypeError(f"{text!r} is not an empty folder")
    return path


def version(text: str) -> str:
    parse_version(text)
    return text


def link(text: str) -> str:
    if not text.endswith("/"):
        raise argparse.ArgumentTypeError(f"{text!r} does not end in /")
    return text


def untracked(clone: Path) -> list[str]:
    listed = git(clone, "ls-files", "--others", "-z", "ui/src").split("\0")
    return [path for path in listed if path not in ("", CONTRACT_TYPES)]


def write(folder: Path, page: dict[str, bytes]) -> None:
    beside = next(parent for parent in folder.parents if parent.exists())
    inside = folder.relative_to(beside)
    empty = folder.exists()
    whole = beside / uuid4().hex
    try:
        for path, content in page.items():
            file = Path(whole, *inside.parts[1:], path)
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
        if empty:
            folder.rmdir()
        try:
            whole.rename(beside / inside.parts[0])
        except OSError:
            if empty:
                folder.mkdir()
            raise
    finally:
        rmtree(whole, ignore_errors=True)


def main(argv: list[str], /) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=folder)
    parser.add_argument("--version", type=version, required=True)
    parser.add_argument("--link", type=link, required=True)
    given = parser.parse_args(argv)
    ui = ui_folder()
    if stray := untracked(ui.parent):
        sys.exit("\n".join(["no page written: git does not track these files", *stray]))
    built = contract(discover(ritmelli.features))
    write(given.folder, files(built, ui, given.version, given.link))


if __name__ == "__main__":
    main(sys.argv[1:])
