"""Which build the running exe is, from the two files its recipe puts in _internal."""

import re
import sys
from pathlib import Path
from typing import NamedTuple


class Build(NamedTuple):
    version: str
    commit: str
    channel: str


def channel_of(version: str) -> str:
    return "test" if re.fullmatch(r"0\.900\.\d+", version) else "production"


def build() -> Build | None:
    """None from the source, which no recipe froze."""
    if not getattr(sys, "frozen", False):
        return None
    shipped = Path(sys.executable).parent / "_internal"
    version, commit = (
        (shipped / name).read_text("ascii") for name in ("version.txt", "commit.txt")
    )
    return Build(version, commit, channel_of(version))
