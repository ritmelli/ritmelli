import json
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel.codec import Json
from ritmelli.reports.installation import Installation as RealInstallation
from ritmelli.reports.report import Report
from ritmelli.reports.report_test import REPORT
from ritmelli.storage import disk

YES = TelemetryState("on", "3")


class Installation(RealInstallation):
    def draw(self, may: Callable[[], bool] = lambda: True) -> None:
        super().draw(may)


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
    assert not any(tmp_path.iterdir())
    installation.draw()
    monkeypatch.setattr(Path, "unlink", refused)
    installation.forget()
    assert not installation.may(YES, "3")
    assert (tmp_path / "installation.json").read_bytes() == b""


def test_a_forgotten_code_left_the_disk_once_its_file_is_empty_deleted_or_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    emptying, deleting = (os, "truncate"), (Path, "unlink")
    for refused in ((emptying, deleting), (emptying,), (deleting,), (), ()):
        installation = Installation(tmp_path)
        if refused:
            installation.draw()
        with monkeypatch.context() as held:
            for owner, name in refused:
                held.setattr(owner, name, Mock(side_effect=PermissionError))
            left = installation.forget()
        assert installation.id is None
        assert left == (Installation(tmp_path).id is None) == (len(refused) < 2)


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


def test_a_report_with_a_code_leaves_only_while_that_code_is_the_one_of_now(
    tmp_path: Path,
) -> None:
    installation = Installation(tmp_path)
    no, older = TelemetryState("off", "3"), TelemetryState("on", "2")

    def leave(code: str | None, choice: TelemetryState, shown: str) -> list[bool]:
        """An automatic report and one a person asked for."""
        told = REPORT | {"installation": code}
        both = [Report.read(told | {"by_person": each}) for each in (False, True)]
        return [installation.may_leave(each, choice, shown) for each in both if each]

    def wait(code: str | None) -> list[bool]:
        told: dict[str, Json] = {"installation": code}
        both = (told | {"by_person": each} for each in (False, True))
        return [installation.may_wait(each) for each in both]

    assert leave(None, YES, "3") == [False, True]
    installation.draw()
    before = installation.id
    installation.draw()
    assert leave(installation.id, YES, "3") == [True, True]
    assert leave(before, YES, "3") == [False, False]
    assert leave(installation.id, no, "3") == [False, False]
    assert leave(installation.id, older, "2") == [False, False]
    assert leave(installation.id, YES, "4") == [False, True]
    assert leave(None, no, "3") == [False, True]
    assert leave(None, older, "2") == [False, False]
    asked = [wait(each) for each in (installation.id, before, None)]
    assert asked == [[True, True], [False, False], [False, True]]
    installation.forget()
    assert (wait(before), wait(None)) == ([False, False], [False, True])
