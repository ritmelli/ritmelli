from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli import diagnostics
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
def test_each_run_says_its_build_or_none_when_the_files_of_the_build_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = Build("1.2.0", "0" * 40, "production")
    answers = [given, None, FileNotFoundError(), UnicodeError()]
    monkeypatch.setattr(run, "build", Mock(side_effect=answers))
    assert [run.main([]) for _ in answers] == [0] * 4
    starts = [each for each in told(tmp_path) if each["kind"] == "start"]
    said = [[each.get(name) for name in Build._fields] for each in starts]
    assert said == [[*given], *[[None] * 3] * 3]


@pytest.mark.usefixtures("first")
def test_an_error_of_the_window_is_in_the_journal_with_what_the_app_told_before_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def show(*_: object) -> None:
        diagnostics.reason("deck.late", seconds=1.5)
        raise RuntimeError("Nome Secreto")

    monkeypatch.setattr(window, "show", show)
    with pytest.raises(RuntimeError):
        run.main([])
    [_, late, fault, end] = told(tmp_path)
    assert (late["code"], fault["fault"]["type"]) == ("deck.late", "RuntimeError")
    assert end["cause"] == "fault"
