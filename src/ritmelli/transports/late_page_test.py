import asyncio
import socket
import threading
from asyncio import base_events
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web

from ritmelli.transports import run
from ritmelli.transports.run_journal_test import told
from ritmelli.transports.run_test import first as first

OTHERS = (
    ("ValueError", base_events.__file__, "_attach"),
    ("AssertionError", base_events.__file__, "_detach"),
    ("AssertionError", __file__, "_attach"),
)


@pytest.fixture(autouse=True)
def debug_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """Outside Windows, asyncio tells of a page it could not attach only in its debug
    mode."""
    monkeypatch.setenv("PYTHONASYNCIODEBUG", "1")


async def late_pages(runner: web.AppRunner, close: Awaitable[None], /) -> None:
    """A page connects in each of the last two turns of the loop before the last site
    closes, since Linux takes one turn more than Windows to attach it."""
    pages: list[socket.socket] = []
    for _ in range(2):
        pages.append(socket.create_connection(runner.addresses[-1]))
        await asyncio.sleep(0)
    await close
    for page in pages:
        page.close()


def raising(error: str, file: str, name: str, /) -> Callable[[], None]:
    made: dict[str, Any] = {}
    exec(compile(f"def {name}(): raise {error}", file, "exec"), made)
    return made[name]


def faults(data: Path, /) -> list[tuple[str, str, bool]]:
    kept = [each for each in told(data) if each.get("where") == "asyncio"]
    return [
        (each["fault"]["type"], each["fault"]["frames"][-1]["function"], each["opens"])
        for each in kept
    ]


@pytest.mark.usefixtures("first")
def test_of_what_breaks_as_the_app_closes_only_a_late_page_opens_no_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    real = web.AppRunner.cleanup

    async def cleanup(runner: web.AppRunner, /) -> None:
        loop = asyncio.get_running_loop()
        loop.call_exception_handler({"message": "nothing raised"})
        for other in OTHERS:
            loop.call_soon(raising(*other))
        await late_pages(runner, real(runner))

    monkeypatch.setattr(web.AppRunner, "cleanup", cleanup)
    run.main([])
    others = [(error, name, True) for error, _, name in OTHERS]
    assert faults(tmp_path) == [*others, ("AssertionError", "_attach", False)]
    assert "nothing raised" in caplog.text
    assert caplog.text.count("Traceback") == len(OTHERS)


@pytest.mark.usefixtures("first")
def test_a_late_page_while_the_app_stays_open_opens_a_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real, closed = run.home_site, threading.Event()

    async def home_site(runner: web.AppRunner, *_: object) -> run.Home:
        home = await real(runner, run.HOST, 0)
        await late_pages(runner, home.close())
        closed.set()
        return home

    def show(*_: object) -> None:
        assert closed.wait(1)

    monkeypatch.setattr(run, "routed_address", lambda: run.HOST)
    monkeypatch.setattr(run, "home_site", home_site)
    monkeypatch.setattr(run.window, "show", show)
    run.main([])
    assert faults(tmp_path) == [("AssertionError", "_attach", True)]
