import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel.codec import Json
from ritmelli.reports.installation import Installation
from ritmelli.storage import disk

YES = TelemetryState("on", "3")


def test_each_draw_gives_another_code_that_an_app_opened_again_reads(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "reports"
    installation = Installation(folder)
    assert installation.id is None
    before = datetime.now(UTC)
    installation.draw()
    first = installation.id
    installation.draw()
    again = Installation(folder)
    assert again.id == installation.id != first
    assert again.since == installation.since
    assert again.since is not None
    assert before <= again.since <= datetime.now(UTC)


def test_a_no_leaves_no_code_and_neither_does_a_draw_the_disk_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(*_: object) -> None:
        raise PermissionError

    installation = Installation(tmp_path)
    installation.draw()
    with monkeypatch.context() as full:
        full.setattr(disk, "write", refused)
        installation.draw()
    assert (installation.id, Installation(tmp_path).since) == (None, None)
    installation.draw()
    monkeypatch.setattr(Path, "unlink", refused)
    installation.forget()
    assert not installation.may(YES, "3")


def test_a_crooked_file_reads_as_no_code(tmp_path: Path) -> None:
    file = tmp_path / "installation.json"
    code = "0123456789abcdef" * 2
    file.write_text(json.dumps({"id": code, "since": 1.5}), encoding="utf-8")
    assert Installation(tmp_path).id == code
    crooked: list[Json] = [
        {"id": code[1:], "since": 1.5},
        {"id": code + "0", "since": 1.5},
        {"id": code[1:] + "g", "since": 1.5},
        {"id": code, "since": "now"},
        {"id": code, "since": float("1798236369E845092")},
        {"id": code, "since": 1e17},
        {"id": code, "since": float("nan")},
    ]
    for each in crooked:
        file.write_text(json.dumps(each), encoding="utf-8")
        installation = Installation(tmp_path)
        assert installation.since is None
        assert not installation.may(YES, "3")


def test_a_report_leaves_unasked_only_with_a_code_and_a_yes_to_a_text_that_sends(
    tmp_path: Path,
) -> None:
    installation = Installation(tmp_path)
    assert not installation.may(YES, "3")
    installation.draw()
    assert installation.may(YES, "3")
    assert not installation.may(YES, "4")
    assert not installation.may(YES, None)
    assert not installation.may(TelemetryState("on", "2"), "2")
