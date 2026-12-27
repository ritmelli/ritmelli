import json
from threading import Event
from typing import Any

import pytest

from ritmelli.kernel import Role
from ritmelli.kernel.keeper import Keeper, Snapshot
from ritmelli.transports import mock
from ritmelli.transports.mock_test import asked


def test_the_app_stops_only_when_its_last_change_is_told(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    by_cookie, telling = mock.by_cookie, Event()

    def joined(keeper: Keeper, /) -> Any:
        def held(_: Snapshot, /) -> None:
            telling.set()
            Event().wait(0.5)

        def read() -> None:
            hosted = json.loads(capsys.readouterr().out)["hosted"]
            with asked(hosted.removeprefix("http://"), "GET", "/api/events"):
                keeper.submit("volume", {"step": "down"}, Role.PC, "")
                telling.wait()

        keeper.subscribe(held)
        monkeypatch.setattr("sys.stdin.read", read)
        return by_cookie(keeper)

    monkeypatch.setattr(mock, "by_cookie", joined)
    assert (mock.main([]), capsys.readouterr().err) == (0, "")
