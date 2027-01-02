import os
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli import diagnostics
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.ports.sound_device.start_test import until
from ritmelli.reports.compose import Reports
from ritmelli.reports.compose_test import drafted
from ritmelli.reports.installation import Installation
from ritmelli.reports.limits import Limits
from ritmelli.reports.listener_test import app
from ritmelli.reports.post_test import dsn as dsn
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.sender import Sender
from ritmelli.reports.sender_test import NO
from ritmelli.reports.spool import MOST_WAITING, Spool
from ritmelli.reports.spool_test import refuse, refused, seeded
from ritmelli.reports.start_test import BUILT, arrived
from ritmelli.reports.start_test import built as built


def files(folder: Path) -> list[str]:
    return [each.name for each in (folder / "waiting").glob("*")]


@pytest.mark.parametrize("answers", [(False,), (False, True)])
def test_a_report_that_waits_for_the_disk_at_a_no_is_not_there_after_the_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answers: tuple[bool, ...]
) -> None:
    """Another program lets limits.json go only once the sender ended its cleanup."""
    held, let_go = threading.Event(), threading.Event()
    replace, close = os.replace, Limits.close

    def replaced(source: str, target: Path) -> None:
        if target.name == "limits.json":
            held.set()
            let_go.wait(1)
        replace(source, target)

    def closed(limits: Limits) -> None:
        let_go.set()
        close(limits)

    monkeypatch.setattr(os, "replace", replaced)
    monkeypatch.setattr(Limits, "close", closed)
    with app(tmp_path, TelemetryState()) as now:
        now.choose(True)
        assert until(lambda: now.code.id is not None)
        code = now.code.id
        diagnostics.health("a.wrong", opens=True)
        assert held.wait(1)
        now.choose(*answers)
        drawn = answers[-1]
        assert until(lambda: now.code.id != code and bool(now.code.id) == drawn)
        assert not let_go.is_set()
    assert (files(tmp_path), arrived()) == ([], [])


def test_a_no_before_during_or_after_a_write_leaves_no_report_with_the_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first no finds the file of the code held by another program too."""
    installation, clear = Installation(tmp_path), Spool.clear
    spool = Spool(tmp_path, installation.may_wait)

    def put(*_: object) -> bool:
        return spool.put(REPORT | {"installation": code})

    def forgotten(_: int) -> None:
        installation.forget()

    def cleared(_: Spool) -> None:
        clear(spool)
        put()

    installation.draw(lambda: True)
    code = installation.id
    with monkeypatch.context() as slow:
        flush = Mock(side_effect=forgotten)
        slow.setattr(os, "fsync", flush)
        slow.setattr(os, "truncate", refused)
        refuse(slow, "unlink", tmp_path / "installation.json")
        assert not put() and not put()
        assert (flush.call_count, files(tmp_path)) == (1, [])
        assert Installation(tmp_path).id == code
    installation.draw(lambda: True)
    code = installation.id
    assert put() and files(tmp_path) == [f"{REPORT['id']}.json"]
    monkeypatch.setattr(Spool, "clear", cleared)
    sender = Sender(spool, None, installation, "3", lambda _: True)
    sender.follow(NO)
    sender.stop()
    assert files(tmp_path) == []


def test_a_draft_that_a_no_took_back_is_unsaved_and_takes_the_place_of_no_report(
    tmp_path: Path,
) -> None:
    installation = Installation(tmp_path)
    spool = Spool(tmp_path, installation.may_wait)
    reports = Reports(spool, Limits(tmp_path / "limits.json"), BUILT)
    installation.draw(lambda: True)
    draft = drafted(reports, installation=installation.id)
    installation.draw(lambda: True)
    told = REPORT | {"installation": installation.id}
    full = [told | {"id": f"{n}"} for n in range(int(MOST_WAITING))]
    seeded(tmp_path / "waiting", full)
    assert (reports.keep(draft, ""), spool.waiting()) == ("unsaved", full)
