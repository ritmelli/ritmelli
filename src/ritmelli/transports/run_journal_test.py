from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.journal import FILE
from ritmelli.diagnostics.journal_test import lines
from ritmelli.machine.build import Build
from ritmelli.ports.window import run as window
from ritmelli.transports import run
from ritmelli.transports.run_test import first as first


def told(data: Path, /) -> list[Record]:
    return lines(data / "Ritmelli" / "logs" / FILE)


@pytest.mark.usefixtures("first")
def test_each_run_says_its_build_or_why_the_files_of_the_build_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = Build("1.2.0", "0" * 40, "production")
    answers = [given, None, FileNotFoundError(), UnicodeError()]
    monkeypatch.setattr(run, "build", Mock(side_effect=answers))
    assert [run.main([]) for _ in answers] == [0] * 4
    starts = [each for each in told(tmp_path) if each["kind"] == "start"]
    said = [[each.get(name) for name in Build._fields] for each in starts]
    assert said == [[*given], *[[None] * 3] * 3]
    faults = [each for each in told(tmp_path) if each["kind"] == "fault"]
    unread = [(each["where"], each["fault"]["type"]) for each in faults]
    assert unread == [("build", "FileNotFoundError"), ("build", "UnicodeError")]


@pytest.mark.usefixtures("first")
def test_an_error_of_the_window_is_in_the_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(window, "show", Mock(side_effect=RuntimeError))
    with pytest.raises(RuntimeError):
        run.main([])
    [_, fault, _] = told(tmp_path)
    assert fault["fault"]["type"] == "RuntimeError"
