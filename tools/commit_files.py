"""The LICENSE and the files of src/ and ui/ in the commit that a clone is on, each with
the bytes of its object. A byte of a name that is not UTF-8 comes out as surrogateescape
writes it.

No attribute, no replaced object, no GIT_WORK_TREE and no change with no commit reaches
them, and git is told to fetch none. With no commit, no git, an object that the clone
does not hold whole, or a link or a submodule, which is no plain file, it ends with one
line and gives no file."""

import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from subprocess import CompletedProcess

from check import GIT_TIMEOUT

GIT = ("git", "--git-dir=.git", "--work-tree=.", "--no-replace-objects")
NO_FETCH = {"GIT_NO_LAZY_FETCH": "1"}
NO_PAGE = "no page written: it comes from the commit that this clone is on, and git"
PLAIN_FILE = (b"100644", b"100755")


def git(root: Path, asked: bytes, *args: str) -> CompletedProcess[bytes]:
    return subprocess.run(
        [*GIT, *args],
        cwd=root,
        env=os.environ | NO_FETCH,
        input=asked,
        capture_output=True,
        timeout=GIT_TIMEOUT,
    )


def committed(root: Path) -> dict[str, bytes]:
    try:
        listed = git(root, b"", "ls-tree", "-r", "-z", "HEAD", "LICENSE", "src", "ui")
    except FileNotFoundError:
        sys.exit(f"{NO_PAGE} is not on this PC")
    if listed.returncode:
        sys.exit(f"{NO_PAGE} does not give the list of its files")
    rows = [row.split(b"\t", 1) for row in listed.stdout.split(b"\0")[:-1]]
    if any(kept.split()[0] not in PLAIN_FILE for kept, _ in rows):
        sys.exit(f"{NO_PAGE} has a link or a submodule in it, not only files")
    ids = b"".join(kept.split()[2] + b"\n" for kept, _ in rows)
    read = git(root, ids, "cat-file", "--batch")
    rest = BytesIO(read.stdout)
    files: dict[str, bytes] = {}
    for _, path in rows:
        told = rest.readline().split()
        if read.returncode or told[1] == b"missing":
            sys.exit(f"{NO_PAGE} does not have every file of it")
        files[path.decode(errors="surrogateescape")] = rest.read(int(told[2]) + 1)[:-1]
    return files
