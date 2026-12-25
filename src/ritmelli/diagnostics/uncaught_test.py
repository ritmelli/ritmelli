import asyncio
import logging
import re
import sys
import threading
from collections.abc import Generator
from concurrent.futures import Future
from contextlib import contextmanager

import pytest

from ritmelli.diagnostics import uncaught
from ritmelli.diagnostics.calls import Record


@contextmanager
def outside_pytest() -> Generator[None]:
    """pytest hears the same errors, with hooks and handlers of its own."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sys, "excepthook", sys.__excepthook__)
        patch.setattr(sys, "unraisablehook", sys.__unraisablehook__)
        patch.setattr(threading, "excepthook", threading.__excepthook__)
        patch.setattr(logging.root, "handlers", [])
        yield


def breaks(*_: object) -> None:
    raise ZeroDivisionError("Nome Secreto")


def ran(thread: threading.Thread, /) -> None:
    thread.start()
    thread.join()


def on_a_thread() -> None:
    ran(threading.Thread(target=breaks))


def on_a_named_thread() -> None:
    ran(threading.Thread(target=breaks, name="ritmelli-pump"))


def on_a_timer() -> None:
    ran(threading.Timer(0.0, breaks))


def handed_by_the_kernel() -> None:
    def drain() -> None:
        try:
            breaks()
        except ZeroDivisionError as error:
            sys.excepthook(type(error), error, error.__traceback__)

    ran(threading.Thread(target=drain))


def on_a_future() -> None:
    done: Future[None] = Future()
    done.add_done_callback(breaks)
    done.set_result(None)


def on_a_task() -> None:
    async def work() -> None:
        breaks()

    async def main() -> None:
        task = asyncio.create_task(work())
        await asyncio.sleep(0)
        del task

    asyncio.run(main())


def on_a_finalizer() -> None:
    class Held:
        __del__ = breaks

    Held()


WORKS = {
    "breaks": on_a_thread,
    "ritmelli-pump": on_a_named_thread,
    "Timer": on_a_timer,
    "drain": handed_by_the_kernel,
    "concurrent.futures": on_a_future,
    "asyncio": on_a_task,
    "native": on_a_finalizer,
}


def test_an_error_nobody_caught_is_a_fault_and_leaves_the_same_stack_in_the_errors(
    recorded: list[Record], capsys: pytest.CaptureFixture[str]
) -> None:
    def stacks() -> list[str]:
        written: list[str] = []
        for work in WORKS.values():
            work()
            written.append(re.sub(r"0x\w+|\d+", "", capsys.readouterr().err))
        return written

    with outside_pytest():
        before = stacks()
        with uncaught.heard():
            after = stacks()
    assert after == before
    written_once = [each.count("ZeroDivisionError: Nome Secreto") for each in after]
    assert written_once == [1] * len(WORKS)
    told = [(each["where"], each["opens"]) for each in recorded]
    assert told == [(where, True) for where in WORKS]
    assert {each["fault"]["frames"][-1]["function"] for each in recorded} == {"breaks"}


def test_a_thread_that_exits_and_a_line_with_no_error_tell_nothing(
    recorded: list[Record],
) -> None:
    with outside_pytest(), uncaught.heard():
        ran(threading.Thread(target=sys.exit))
        logging.getLogger("asyncio").error("a task was destroyed")
    assert recorded == []


def test_each_logger_writes_what_it_wrote_with_nobody_listening(
    capsys: pytest.CaptureFixture[str],
) -> None:
    own, silent, low = map(logging.getLogger, ("own", "silent", "low"))

    def written() -> str:
        for logger in (logging.getLogger("aiohttp.server"), own, silent):
            logger.warning(logger.name)
        low.info(low.name)
        return capsys.readouterr().err

    with outside_pytest(), pytest.MonkeyPatch.context() as patch:
        patch.setattr(own, "handlers", [logging.StreamHandler()])
        patch.setattr(silent, "handlers", [logging.NullHandler()])
        patch.setattr(low, "level", logging.INFO)
        before = written()
        with uncaught.heard():
            assert (written(), before) == (before, "aiohttp.server\nown\n")


def test_what_was_there_comes_back_when_it_ends() -> None:
    def hearing() -> list[object]:
        hooks = [sys.excepthook, threading.excepthook, sys.unraisablehook]
        return [*hooks, *logging.root.handlers]

    before = hearing()
    with pytest.raises(KeyError), uncaught.heard():
        raise KeyError
    assert hearing() == before
