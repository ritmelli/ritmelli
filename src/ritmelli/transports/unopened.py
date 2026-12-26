"""The app that breaks before it opens, when a module that transports.run needs does not
import. The journal opens in transports.run, so here one opens only for that fault."""

from collections.abc import Generator
from contextlib import contextmanager, suppress

from ritmelli.machine import single_instance
from ritmelli.machine.single_instance import INSTANCE
from ritmelli.storage.legacy import folder
from ritmelli.transports.run_journal import run_journal


@contextmanager
def recorded() -> Generator[None]:
    """The error goes on as it came, also when it cannot be recorded. An app that is
    already open keeps the journal to itself. The lock goes once the journal ends: this
    process lives while the dialog of its error is open, and the next app would take it
    for an open one."""
    try:
        yield
    except Exception:
        with suppress(Exception):
            if held := single_instance.claim(INSTANCE):
                try:
                    with run_journal(folder.found(folder.base())):
                        raise
                finally:
                    held.release()
        raise
