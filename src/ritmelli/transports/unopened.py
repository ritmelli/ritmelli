"""The app that breaks before it opens, when a module that transports.run needs does not
import. The journal opens in transports.run, so here one opens only for that fault."""

from collections.abc import Generator
from contextlib import contextmanager, suppress
from threading import Thread

from ritmelli.machine import error_dialog, single_instance
from ritmelli.machine.single_instance import INSTANCE, Claim
from ritmelli.storage.legacy import folder
from ritmelli.transports.run_journal import run_journal


def _let_go(held: Claim, writer: Thread | None, /) -> None:
    if writer:
        writer.join()
    held.release()


@contextmanager
def recorded() -> Generator[None]:
    """The error goes on as it came, also when it cannot be recorded. An app that is
    already open keeps the journal to itself. This process lives while the dialog of its
    error is open, and the next app would take it for an open one, so the lock goes once
    the journal is written. Another thread waits for that. A slow disk holds the dialog
    only while the journal opens, and up to LAST_WORDS_S as it ends."""
    try:
        yield
    except Exception:
        with suppress(Exception):
            if held := single_instance.claim(INSTANCE):
                writer = None
                try:
                    with run_journal(folder.found(folder.base())) as writer:
                        raise
                finally:
                    last = Thread(target=_let_go, args=(held, writer), daemon=True)
                    last.start()
                    error_dialog.let_threads_run(last)
        raise
