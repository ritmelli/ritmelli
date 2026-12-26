"""Writes the page of the app to a new folder that a web server can serve as it is:

    uv run python tools/page.py FOLDER --version 1.2.3 --link link/

The page is that of the commit this clone is on, made by its code: a change with no
commit shows only in the --mock of the app. Attributes in .git/info/attributes, or of
the system, can change the page. FOLDER must not exist, and its parent must. It appears
whole, in one move, or not at all: the last of two runs to it fails. A run that is
killed, or whose cleanup the system refuses, can leave a ritmelli-page-... folder beside
it, and the next one works. No bytecode is saved: a full disk would cut it. The version
is the tag of that commit. The link goes from the page to the app, so it ends in /."""

import argparse
import re
import signal
import sys
import tarfile
from io import BytesIO
from pathlib import Path
from shutil import rmtree
from uuid import uuid4

ROOT = Path(__file__).parents[1]
ARCHIVE = "git --git-dir=.git -c core.attributesFile= archive HEAD LICENSE src ui"
NO_PAGE = "no page written: it comes from the commit that this clone is on, and git"


def committed() -> bytes:
    from check import ran

    try:
        done = ran(ROOT, [*ARCHIVE.split()])
    except FileNotFoundError:
        sys.exit(f"{NO_PAGE} is not on this PC")
    if done.returncode:
        sys.exit(f"{NO_PAGE} gives none")
    return done.stdout


def built(source: Path, version: str, link: str) -> dict[str, bytes]:
    with tarfile.open(fileobj=BytesIO(committed())) as tar:
        tar.extractall(source, filter="data")
    sys.path.insert(0, str(source / "src"))
    import ritmelli.features
    from ritmelli.kernel.command import discover
    from ritmelli.kernel.contract import contract
    from ritmelli.transports.hosted import files

    return files(contract(discover(ritmelli.features)), source / "ui", version, link)


def main(argv: list[str], /) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--version", required=True)
    parser.add_argument("--link", required=True)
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
    beside = folder.with_name(f"ritmelli-page-{uuid4().hex}")
    try:
        try:
            page = built(beside / "source", given.version, given.link)
            for path, content in page.items():
                file = beside / "page" / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(content)
            (beside / "page").rename(folder)
        finally:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
    finally:
        rmtree(beside, ignore_errors=True)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main(sys.argv[1:])
