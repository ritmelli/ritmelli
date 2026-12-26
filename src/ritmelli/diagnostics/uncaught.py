"""What hears an error that nobody caught: one the kernel hands to sys.excepthook, one
that ends a thread, one raised where Python has no caller to give it to, and one that
the app or a library logs, such as the retry of the home network, asyncio, aiohttp or
pywebview. Each tells its fault, and then Python does what it did before."""

import logging
import re
import sys
import threading
from collections.abc import Generator
from contextlib import contextmanager
from types import TracebackType
from typing import override

from ritmelli.diagnostics.calls import fault

NUMBERED = re.compile(r"Thread-\d+(?: \((.+)\))?")


def _tell(error: BaseException | None, where: str, /) -> None:
    """SystemExit ends a thread too, and is no error."""
    if isinstance(error, Exception):
        fault(error, where)


def _running() -> str:
    """The function this thread runs, or the name the code gave to the thread. Python
    numbers the other names, and the number changes from one start to the next."""
    thread = threading.current_thread()
    numbered = NUMBERED.fullmatch(thread.name)
    return thread.name if numbered is None else numbered[1] or type(thread).__name__


class Ear(logging.Handler):
    """Hears each logger from the root. Python writes to stderr by itself only a line
    that no handler hears, so the ear writes the line that only it hears."""

    @override
    def emit(self, record: logging.LogRecord) -> None:
        if record.exc_info:
            _tell(record.exc_info[1], record.name)
        logger, hearing = logging.getLogger(record.name), list[logging.Handler]()
        while logger:
            hearing += logger.handlers
            logger = logger.parent
        if hearing == [self] and logging.lastResort:
            logging.lastResort.handle(record)


@contextmanager
def heard() -> Generator[None]:
    """Hears them until it ends, and then puts back what was there."""
    before = sys.excepthook, threading.excepthook, sys.unraisablehook
    on_handed, on_ended, on_ignored = before
    ear = Ear(logging.WARNING)

    def handed(
        kind: type[BaseException], error: BaseException, trace: TracebackType | None, /
    ) -> None:
        _tell(error, _running())
        on_handed(kind, error, trace)

    def ended(end: threading.ExceptHookArgs, /) -> None:
        _tell(end.exc_value, _running())
        on_ended(end)

    def ignored(lost: "sys.UnraisableHookArgs", /) -> None:
        _tell(lost.exc_value, "native")
        on_ignored(lost)

    sys.excepthook, threading.excepthook, sys.unraisablehook = handed, ended, ignored
    logging.root.addHandler(ear)
    try:
        yield
    finally:
        logging.root.removeHandler(ear)
        sys.excepthook, threading.excepthook, sys.unraisablehook = before
