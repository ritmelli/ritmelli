import json
from asyncio import wrap_future
from concurrent.futures import Future
from threading import Event
from typing import Any

import pytest

from ritmelli.kernel import Role
from ritmelli.kernel.keeper import Keeper, Reply, Snapshot
from ritmelli.transports import mock
from ritmelli.transports.mock_test import asked


def test_the_app_stops_only_when_its_last_change_is_told(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    by_cookie = mock.by_cookie

    def joined(keeper: Keeper, /) -> Any:
        telling, release = Event(), Event()

        def held(_: Snapshot, /) -> None:
            telling.set()
            release.wait()

        async def wait_for_last_change(reply: Future[Reply], /) -> Reply:
            release.set()
            return await wrap_future(reply)

        def stop() -> None:
            release.set()
            Keeper.stop(keeper)

        def read() -> None:
            hosted = json.loads(capsys.readouterr().out)["hosted"]
            with asked(hosted.removeprefix("http://"), "GET", "/api/events"):
                keeper.submit("volume", {"step": "down"}, Role.PC, "")
                telling.wait()

        keeper.subscribe(held)
        monkeypatch.setattr("asyncio.wrap_future", wait_for_last_change)
        monkeypatch.setattr(keeper, "stop", stop)
        monkeypatch.setattr("sys.stdin.read", read)
        return by_cookie(keeper)

    monkeypatch.setattr(mock, "by_cookie", joined)
    assert (mock.main([]), capsys.readouterr().err) == (0, "")
