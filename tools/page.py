"""Writes the page of the app to a new folder that a web server can serve as it is:

    uv run python tools/page.py FOLDER --version 1.2.3 --link link/

The page is that of the commit this clone is on, made by its code: a change with no
commit shows only in the --mock of the app. FOLDER must not exist, and its parent must.
It appears whole, in one move: the last of two runs to it fails. Until then, a failure
or a Ctrl+C leaves nothing. A Ctrl+C right after it leaves the whole page, and the next
run refuses it. A run that is killed, or whose cleanup the system refuses, can leave a
ritmelli-page-... folder beside it, and the next one works. No bytecode is saved: a full
disk would cut it. The version is the tag of that commit. The link goes from the page to
the app, so it ends in /.

A place that lets the page load only from itself serves the covers too. Then the page
takes the start of the address of each cover that the place serves, and the path there
that goes in its place, in one option for each start:

    --pictures https://i.ytimg.com/=pictures/video/

It draws every other cover, and asks no address for it."""

import argparse
import re
import signal
import sys
from pathlib import Path
from shutil import rmtree
from uuid import uuid4

ROOT = Path(__file__).parents[1]


def written(folder: Path, files: dict[str, bytes]) -> None:
    for path, content in files.items():
        file = folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)


def built(
    source: Path, version: str, link: str, pictures: list[str]
) -> dict[str, bytes]:
    from commit_files import committed

    written(source, committed(ROOT))
    sys.path.insert(0, str(source / "src"))
    import ritmelli.features
    from ritmelli.kernel.command import discover
    from ritmelli.kernel.contract import contract
    from ritmelli.transports.hosted import files

    told = contract(discover(ritmelli.features))
    return files(told, source / "ui", version, link, pictures)


def main(argv: list[str], /) -> None:
    from new_folder_move import moved

    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--version", required=True)
    parser.add_argument("--link", required=True)
    parser.add_argument("--pictures", action="append", default=[])
    given = parser.parse_args(argv)
    folder = Path(given.folder).resolve()
    if folder.exists():
        parser.error(f"{given.folder!r} already exists")
    if not folder.parent.is_dir():
        parser.error(f"{given.folder!r} is in a folder that does not exist")
    if not re.fullmatch(r"\d+\.\d+\.\d+", given.version):
        parser.error(f"version {given.version!r} is not three numbers")
    if not given.link.endswith("/"):
        parser.error(f"link {given.link!r} does not end in /")
    for pair in given.pictures:
        if not re.fullmatch(r"https://[^\s=]+/=(?!//|[^/?]*:)[^\s\\]*/", pair):
            form = "https://FROM/=TO/, with no space, no = in FROM"
            parser.error(f"pictures {pair!r} is not {form} and no host or \\ in TO")
    beside = folder.with_name(f"ritmelli-page-{uuid4().hex}")
    try:
        try:
            page = built(beside / "source", given.version, given.link, given.pictures)
            written(beside / "page", page)
            moved(beside / "page", folder)
        finally:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
    finally:
        rmtree(beside, ignore_errors=True)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main(sys.argv[1:])
