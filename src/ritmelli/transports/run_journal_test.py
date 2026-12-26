from collections.abc import Callable
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.journal import FILE
from ritmelli.diagnostics.journal_test import lines
from ritmelli.machine.build import Build
from ritmelli.ports.session import run as session
from ritmelli.transports import run
from ritmelli.transports.run_test import first as first


def told(data: Path, /) -> list[Record]:
    return lines(data / "Ritmelli" / "logs" / FILE)


@pytest.mark.usefixtures("first")
def test_each_run_says_its_build_or_why_the_files_of_the_build_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    versions: list[str] = []

    def prepare(setup: session.Setup, _ready: Callable[[], bool], /) -> None:
        versions.append(setup.app)

    monkeypatch.setattr(session, "prepare", prepare)
    given = Build("1.2.0", "0" * 40, "production")
    answers = [given, None, FileNotFoundError(), UnicodeError()]
    asked = [each for each in answers for _ in ("the journal", "the session port")]
    monkeypatch.setattr(run, "build", Mock(side_effect=asked))
    assert [run.main([]) for _ in answers] == [0] * 4
    starts = [each for each in told(tmp_path) if each["kind"] == "start"]
    said = [[each.get(name) for name in Build._fields] for each in starts]
    assert said == [[*given], *[[None] * 3] * 3]
    faults = [each for each in told(tmp_path) if each["kind"] == "fault"]
    unread = [(each["where"], each["fault"]["type"]) for each in faults]
    assert unread == [("build", "FileNotFoundError"), ("build", "UnicodeError")]
    assert versions == ["1.2.0", "source", "source", "source"]
