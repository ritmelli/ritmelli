import logging

import pytest

from ritmelli.diagnostics.calls import Record
from ritmelli.ports.window import run as window
from ritmelli.transports import run
from ritmelli.transports.run_test import first as first


def failed(logger: str, /) -> None:
    logging.getLogger(logger).error("Nome Secreto", exc_info=LookupError())


def test_an_error_nobody_caught_is_a_fault_only_while_the_app_runs(
    first: list[object], recorded: list[Record], monkeypatch: pytest.MonkeyPatch
) -> None:
    def show(*_: object) -> None:
        failed("aiohttp.server")

    monkeypatch.setattr(window, "show", show)
    assert run.main([]) == 0
    failed("asyncio")
    assert [told["where"] for told in recorded] == ["aiohttp.server"]
