import io
import sys
from collections.abc import Callable
from functools import partialmethod
from pathlib import Path

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics.journal import FILE
from ritmelli.diagnostics.journal_test import lines
from ritmelli.kernel.keeper import Keeper
from ritmelli.storage.legacy import folder
from ritmelli.transports import mock


@pytest.mark.parametrize("kept", [True, False])
def test_a_mock_keeps_a_journal_only_in_a_data_folder_it_was_given(
    kept: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def tells(keeper: Keeper, asked: Callable[[Keeper], None], /) -> None:
        diagnostics.reason("keeper.asked")
        asked(keeper)

    for name in ("start", "stop"):
        monkeypatch.setattr(Keeper, name, partialmethod(tells, getattr(Keeper, name)))
    monkeypatch.setattr(folder, "base", lambda: tmp_path / "real")
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    assert mock.main(["--data", str(tmp_path)] if kept else []) == 0
    file = tmp_path / "Ritmelli" / "logs" / FILE
    assert [*tmp_path.rglob(FILE)] == [file] * kept
    told = ["start", "reason", "reason", "end"]
    assert not kept or [each["kind"] for each in lines(file)] == told
