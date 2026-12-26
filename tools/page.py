"""Writes the page of the app to a folder that a web server can serve as it is:

    uv run python tools/page.py FOLDER --version 1.2.3 --link link/

FOLDER is new or empty, and a run that fails leaves it so. An empty one is filled where
it is, so it keeps its owner and its permissions, and index.html is the last to enter
it. A run that is killed, or whose cleanup a Ctrl+C or the system stops, can
leave part of its work in FOLDER, which the next run refuses until that is deleted.
Most of the page comes from ui/src, and part of its texts from src. Both must have each
file that git tracks there and no other, but for the types of the contract, which the
page leaves out, and the __pycache__ folders of src. The version is the one of the tag
that this clone is on, which SOURCE.txt points to. The link is the address, from that of
the page, under which the page will reach the app, so it ends in /.

With --pictures, the page loads its covers through the place that serves it. Each value
is a pair FROM=TO, such as https://i.ytimg.com/=pictures/video/: the start of an address
and what takes its place. A cover whose address starts with no FROM is a drawn one."""

import argparse
import re
import sys
from contextlib import suppress
from pathlib import Path
from shutil import rmtree
from uuid import uuid4

from check import git

import ritmelli.features
from ritmelli.kernel.command import discover
from ritmelli.kernel.contract import contract
from ritmelli.transports.hosted import files, source_files
from ritmelli.transports.screen import ui_folder
from ritmelli.update.manifest import parse_version

CONTRACT_TYPES = "ui/src/contract.d.ts"
INDEX = "index.html"
PAIR = re.compile(r"https://[^\s=]+/=\S*/")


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


def pair(text: str) -> str:
    if not PAIR.fullmatch(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not https://FROM/=TO/")
    return text


def unlike_git(ui: Path) -> list[str]:
    clone = ui.parent
    tracked = git(clone, "ls-files", "-z", "ui/src", "src").split("\0")[:-1]
    code = [path for path in source_files(clone) if path.parent.name != "__pycache__"]
    found = [path.relative_to(clone).as_posix() for path in (*source_files(ui), *code)]
    known = (*tracked, CONTRACT_TYPES)
    lost = [path for path in tracked if path not in found]
    stray = [path for path in found if path not in known]
    return [
        *(f"tracked by git but not found: {path}" for path in lost),
        *(f"not tracked by git: {path}" for path in stray),
    ]


def write(folder: Path, page: dict[str, bytes]) -> None:
    created = [each for each in (folder, *folder.parents) if not each.exists()]
    whole = folder / uuid4().hex
    others = dict.fromkeys(path.split("/")[0] for path in page if path != INDEX)
    moved: list[str] = []
    try:
        for path, content in page.items():
            file = whole / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
        for name in (*others, INDEX):
            moved.append(name)
            (whole / name).rename(folder / name)
        whole.rmdir()
    except BaseException:
        with suppress(OSError):
            whole.mkdir()
        for name in reversed(moved):
            with suppress(OSError):
                (folder / name).rename(whole / name)
        rmtree(whole, ignore_errors=True)
        for each in created:
            with suppress(OSError):
                each.rmdir()
        raise


def main(argv: list[str], /) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=folder)
    parser.add_argument("--version", type=version, required=True)
    parser.add_argument("--link", type=link, required=True)
    parser.add_argument("--pictures", type=pair, nargs="+")
    given = parser.parse_args(argv)
    ui = ui_folder()
    if lines := unlike_git(ui):
        sys.exit("\n".join(["no page written: what it found differs from git", *lines]))
    built = contract(discover(ritmelli.features))
    write(given.folder, files(built, ui, given.version, given.link, given.pictures))


if __name__ == "__main__":
    main(sys.argv[1:])
