"""The LICENSE and the files of src/ and ui/ in the commit that a clone is on, each with
the bytes of its object.

No attribute, no replaced object and no change with no commit reaches them, and git is
told to fetch none. With no commit, no git, or an object that the clone does not hold
whole, it ends with one line and gives no file."""

import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from subprocess import CompletedProcess

from check import GIT_TIMEOUT

GIT = ("git", "--git-dir=.git", "--no-replace-objects")
NO_FETCH = {"GIT_NO_LAZY_FETCH": "1"}
NO_PAGE = "no page written: it comes from the commit that this clone is on, and git"


def git(root: Path, asked: str, *args: str) -> CompletedProcess[bytes]:
    return subprocess.run(
        [*GIT, *args],
        cwd=root,
        env=os.environ | NO_FETCH,
        input=asked.encode(),
        capture_output=True,
        timeout=GIT_TIMEOUT,
    )


def committed(root: Path) -> dict[str, bytes]:
    try:
        listed = git(root, "", "ls-tree", "-r", "-z", "HEAD", "LICENSE", "src", "ui")
    except FileNotFoundError:
        sys.exit(f"{NO_PAGE} is not on this PC")
    if listed.returncode:
        sys.exit(f"{NO_PAGE} does not give the list of its files")
    rows = [row.split("\t") for row in listed.stdout.decode().split("\0")[:-1]]
    ids = "".join(f"{kept.split()[2]}\n" for kept, _ in rows)
    read = git(root, ids, "cat-file", "--batch")
    rest = BytesIO(read.stdout)
    files: dict[str, bytes] = {}
    for _, path in rows:
        told = rest.readline().split()
        if read.returncode or told[1] == b"missing":
            sys.exit(f"{NO_PAGE} does not have every file of it")
        files[path] = rest.read(int(told[2]) + 1)[:-1]
    return files
