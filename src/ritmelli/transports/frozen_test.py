import gc
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from ritmelli.kernel.keeper import Keeper
from ritmelli.sources import children
from ritmelli.storage.legacy import folder
from ritmelli.transports import mock, run
from ritmelli.transports.run_test import cold, quiet


def test_the_mock_freezes_its_keeper_before_it_serves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tracked: list[Keeper] = []

    def talk() -> str:
        tracked.extend(each for each in gc.get_objects() if isinstance(each, Keeper))
        return ""

    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=talk))
    mock.main([])
    assert tracked == []


def test_the_run_mode_freezes_its_keeper_before_it_serves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    running = run.served(0, None)
    try:
        tracked = [each for each in gc.get_objects() if isinstance(each, Keeper)]
    finally:
        running.close()
    assert tracked == []
