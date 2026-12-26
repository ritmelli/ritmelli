"""Writes the page of the app to a new folder that a web server can serve as it is:

    uv run python tools/page.py FOLDER --version 1.2.3 --link link/

The page is that of the commit this clone is on, made by its code: a change with no
commit shows only in the --mock of the app. FOLDER must not exist, and its parent must.
It appears whole, in one move that never replaces a folder: the last of two runs to it
fails, and so does a run on a disk that has no such move. Until it appears, a failure or
a Ctrl+C leaves nothing. A Ctrl+C right after that leaves the whole page, and the next
run refuses it. A run that is killed, or whose cleanup the system refuses, can leave a
ritmelli-page-... folder beside it, and the next one works. No bytecode is saved: a full
disk would cut it. The version is the tag of that commit. The link goes from the page to
the app, so it ends in /."""

import argparse
import ctypes
import os
import re
import signal
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from shutil import rmtree
from uuid import uuid4

ROOT = Path(__file__).parents[1]
GIT = "git --git-dir=.git --no-replace-objects"
NO_PAGE = "no page written: it comes from the commit that this clone is on, and git"
AT_FDCWD = -100
RENAME_NOREPLACE = 1


def committed(root: Path) -> dict[str, bytes]:
    from check import GIT_TIMEOUT, ran

    try:
        listed = ran(root, [*f"{GIT} ls-tree -r -z HEAD LICENSE src ui".split()])
    except FileNotFoundError:
        sys.exit(f"{NO_PAGE} is not on this PC")
    if listed.returncode:
        sys.exit(f"{NO_PAGE} gives none")
    rows = [row.split("\t") for row in listed.stdout.decode().split("\0")[:-1]]
    asked = "".join(f"{kept.split()[2]}\n" for kept, _ in rows).encode()
    batch = [*f"{GIT} cat-file --batch".split()]
    read = subprocess.run(
        batch, cwd=root, input=asked, capture_output=True, timeout=GIT_TIMEOUT
    )
    rest = BytesIO(read.stdout)
    files: dict[str, bytes] = {}
    for _, path in rows:
        told = rest.readline().split()
        if read.returncode or told[1] == b"missing":
            sys.exit(f"{NO_PAGE} does not have every file of it")
        files[path] = rest.read(int(told[2]) + 1)[:-1]
    return files


def written(folder: Path, files: dict[str, bytes]) -> None:
    for path, content in files.items():
        file = folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)


def moved(page: Path, folder: Path) -> None:
    if sys.platform == "win32":
        page.rename(folder)
        return
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    old, new = os.fsencode(page), os.fsencode(folder)
    if rename(AT_FDCWD, old, AT_FDCWD, new, RENAME_NOREPLACE):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(folder))


def built(source: Path, version: str, link: str) -> dict[str, bytes]:
    written(source, committed(ROOT))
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
            written(beside / "page", page)
            moved(beside / "page", folder)
        finally:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
    finally:
        rmtree(beside, ignore_errors=True)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main(sys.argv[1:])
