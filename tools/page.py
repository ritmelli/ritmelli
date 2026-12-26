"""Writes the page of the app to a new folder that a web server can serve as it is:

    uv run python tools/page.py FOLDER --version 1.2.3 --link link/

The page is the one of the commit that this clone is on, made by the code of that
commit: a change with no commit shows only in the --mock of the app. FOLDER must not
exist, and the folder it goes in must. It appears whole, in one move, or not at all, and
of two runs to one FOLDER the last to end stops with an error. A run that fails, or that
a Ctrl+C stops, leaves nothing else there. One that is killed, or whose cleanup the
system refuses, can leave a folder named ritmelli-page-... beside FOLDER, and the next
one works. The version is the one of the tag that this clone is on, which SOURCE.txt
points to. The link is the address, from that of the page, under which the page will
reach the app, so it ends in /."""

import argparse
import re
import signal
import subprocess
import sys
import tarfile
from io import BytesIO
from pathlib import Path
from shutil import rmtree
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "git --git-dir=.git -c core.attributesFile= archive HEAD LICENSE src ui"
GIT_TIMEOUT = 60.0
NO_PAGE = "no page written: it comes from the commit that this clone is on, and git"


def committed() -> bytes:
    git = ARCHIVE.split()
    try:
        done = subprocess.run(git, cwd=ROOT, capture_output=True, timeout=GIT_TIMEOUT)
    except FileNotFoundError:
        sys.exit(f"{NO_PAGE} is not on this PC")
    if done.returncode:
        said = " ".join(done.stderr.decode(errors="replace").split())
        sys.exit(f"{NO_PAGE} gives none: {said}")
    return done.stdout


def built(archive: bytes, source: Path, version: str, link: str) -> dict[str, bytes]:
    """The page by the code of the commit. Python saves no bytecode meanwhile: on a full
    disk it would leave cut .pyc files in the environment, which stop the next run."""
    with tarfile.open(fileobj=BytesIO(archive)) as tar:
        tar.extractall(source, filter="data")
    sys.dont_write_bytecode = True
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
    archive = committed()
    beside = folder.with_name(f"ritmelli-page-{uuid4().hex}")
    try:
        try:
            beside.mkdir()
            page = built(archive, beside / "source", given.version, given.link)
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
    main(sys.argv[1:])
