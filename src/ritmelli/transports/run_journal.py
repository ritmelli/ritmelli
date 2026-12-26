"""The journal of the app. It says which build runs, and a file of the build that cannot
be read is its first fault."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from threading import Thread

from ritmelli import diagnostics
from ritmelli.diagnostics.journal import journal
from ritmelli.machine.build import build


def _built() -> tuple[dict[str, str], Exception | None]:
    """Nothing from the source. The error, when a file of the build cannot be read."""
    try:
        made = build()
    except (OSError, ValueError) as error:
        return {}, error
    return made._asdict() if made else {}, None


@contextmanager
def run_journal(data_folder: Path, /) -> Generator[Thread]:
    built, unread = _built()
    with journal(data_folder / "logs", built) as writer:
        if unread:
            diagnostics.fault(unread, "build")
        yield writer
