"""The LICENSE and the files of src/ and ui/ in the commit that a clone is on, each with
the bytes of its object.

No attribute, no replaced object and no change with no commit reaches them. With no
commit, no git, or an object that git cannot give whole, it ends with one line and gives
no file."""

import subprocess
import sys
from io import BytesIO
from pathlib import Path

from check import GIT_TIMEOUT, ran

GIT = ("git", "--git-dir=.git", "--no-replace-objects")
NO_PAGE = "no page written: it comes from the commit that this clone is on, and git"


def committed(root: Path) -> dict[str, bytes]:
    tree = [*GIT, "ls-tree", "-r", "-z", "HEAD", "LICENSE", "src", "ui"]
    try:
        listed = ran(root, tree)
    except FileNotFoundError:
        sys.exit(f"{NO_PAGE} is not on this PC")
    if listed.returncode:
        sys.exit(f"{NO_PAGE} gives none")
    rows = [row.split("\t") for row in listed.stdout.decode().split("\0")[:-1]]
    asked = "".join(f"{kept.split()[2]}\n" for kept, _ in rows).encode()
    batch = [*GIT, "cat-file", "--batch"]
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
