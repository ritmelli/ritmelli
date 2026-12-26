import logging
import select
from collections.abc import Iterator
from concurrent.futures import Future
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web

from ritmelli.diagnostics.uncaught_test import outside_pytest
from ritmelli.kernel import Role
from ritmelli.kernel.keeper import Keeper, Reply
from ritmelli.machine import single_instance
from ritmelli.ports.window import run as window
from ritmelli.transports import link, run
from ritmelli.transports.run_journal_test import told
from ritmelli.transports.run_test import first as first

INVITE = "saturday-0123"
OFFERED = (0, INVITE, run.INSTANCE)


@pytest.mark.parametrize(("taken", "raised"), [(True, [0]), (False, [])])
def test_a_link_the_open_app_takes_brings_its_window_and_a_refused_one_does_nothing(
    taken: bool,
    raised: list[object],
    first: list[object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def claim(_name: str, /) -> None:
        pass

    def offer(*given: object) -> bool:
        first.append(given)
        return taken

    def bring_forward(port: int, /) -> bool:
        first.append(port)
        return True

    monkeypatch.setattr(single_instance, "claim", claim)
    monkeypatch.setattr(single_instance, "offer", offer)
    monkeypatch.setattr(single_instance, "bring_forward", bring_forward)
    assert run.opened(INVITE) == 0
    assert first == [OFFERED, *raised]


@pytest.fixture
def clicked() -> Iterator[list[HTTPConnection]]:
    connections: list[HTTPConnection] = []
    yield connections
    for connection in connections:
        connection.close()


@pytest.mark.parametrize(("claimed", "asked"), [("ours", []), (None, [OFFERED])])
def test_the_link_that_opens_the_app_comes_before_one_clicked_while_it_opens(
    claimed: str | None,
    asked: list[object],
    first: list[object],
    clicked: list[HTTPConnection],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    submit, open_port = Keeper.submit, web.TCPSite.start

    def claim(_name: str, /) -> str | None:
        return claimed

    def closed(*given: object) -> None:
        first.append(given)

    def kept(
        keeper: Keeper, name: str, args: Any, role: Role, request: str, /
    ) -> Future[Reply]:
        if args == {"invite": INVITE}:
            select.select([clicked[0].sock], [], [], 0.3)
        first.append((name, args, role))
        return submit(keeper, name, args, role, request)

    async def click(site: web.TCPSite) -> None:
        await open_port(site)
        clicked.append(HTTPConnection("127.0.0.1", site.port, timeout=1))
        clicked[0].request("POST", "/api/command/offer_session", '{"invite": "later"}')

    def show(*_: object) -> None:
        with clicked[0].getresponse():
            first.append("window")

    monkeypatch.setattr(single_instance, "claim", claim)
    monkeypatch.setattr(single_instance, "offer", closed)
    monkeypatch.setattr(Keeper, "submit", kept)
    monkeypatch.setattr(web.TCPSite, "start", click)
    monkeypatch.setattr(window, "show", show)
    assert run.opened(INVITE) == 0
    assert first == [
        *asked,
        ("offer_session", {"invite": INVITE}, Role.PC),
        ("offer_session", {"invite": "later"}, Role.PC),
        "window",
        ("shutdown", {}, Role.PC),
    ]


@pytest.mark.usefixtures("first")
@outside_pytest()
def test_an_error_nobody_caught_in_the_app_a_link_opened_is_a_fault_and_is_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def show(*_: object) -> None:
        logging.getLogger("home").error("no site", exc_info=KeyError())

    monkeypatch.setattr(window, "show", show)
    assert link.main([f"ritmelli://session/{INVITE}"]) == 0
    faults = [each["where"] for each in told(tmp_path) if each["kind"] == "fault"]
    assert (faults, capsys.readouterr().err) == (["home"], "no site\nKeyError\n")
