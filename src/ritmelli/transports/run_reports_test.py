import threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from ritmelli.kernel.keeper import Keeper
from ritmelli.machine.build import Build
from ritmelli.ports.sound_device.start_test import until
from ritmelli.reports import consent
from ritmelli.reports.allowlist import Kept
from ritmelli.reports.destination import DSN
from ritmelli.reports.installation import Installation
from ritmelli.reports.post import Server
from ritmelli.reports.post_test import Answering
from ritmelli.reports.post_test import dsn as dsn
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.sender import NAME, Sender
from ritmelli.reports.spool import Spool
from ritmelli.reports.start_test import arrived
from ritmelli.transports import run
from ritmelli.transports.run_sound_test import saved
from ritmelli.transports.run_test import first as first
from ritmelli.transports.run_test import quiet


def after(
    patch: pytest.MonkeyPatch, owner: type, name: str, then: Callable[[], object]
) -> None:
    real = getattr(owner, name)

    def call(*given: Any) -> Any:
        answer = real(*given)
        then()
        return answer

    patch.setattr(owner, name, call)


@pytest.mark.usefixtures("first")
def test_the_reports_are_ready_before_the_sound_and_stop_with_a_post_that_hangs(
    dsn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    happened, let_go = list[object](), threading.Event()
    texts, reports = tmp_path / consent.TEXTS, tmp_path / "Ritmelli" / "reports"
    texts.parent.mkdir(parents=True)
    texts.write_text('["usage.version"]\nen = "3"\npt = "3"\n', encoding="utf-8")
    saved(tmp_path, {"telemetry.choice": "on", "telemetry.text_version": "3"})
    code = Installation(reports)
    code.draw()
    assert Spool(reports).put(REPORT | {"installation": code.id})
    monkeypatch.setitem(DSN, "test", dsn)
    monkeypatch.setattr(Answering, "reply", b"HTTP/1.1 200 OK\r\n\r\n")
    monkeypatch.setattr(run, "ui_folder", lambda: tmp_path)
    monkeypatch.setattr(run, "build", lambda: Build("0.900.2", "c2", "test"))
    quiet(monkeypatch, happened)
    for owner, name, then in (
        (Kept, "of_steps", partial(happened.append, "tables made")),
        (Server, "__init__", partial(happened.append, "certificates read")),
        (Server, "post", partial(happened.append, "report sent")),
        (Server, "post", let_go.wait),
        (Keeper, "stop", partial(happened.append, "keeper stopped")),
        (Sender, "stop", partial(happened.append, "reports stopped")),
    ):
        after(monkeypatch, owner, name, then)
    running = run.served(0)
    opened = ["tables made", "certificates read", "sound started", "report sent"]
    assert until(lambda: happened == opened)
    [sender] = [each for each in threading.enumerate() if each.name == NAME]
    began = time.monotonic()
    running.close()
    assert time.monotonic() - began < 1
    assert happened[4:] == ["keeper stopped", "reports stopped", "sound stopped"]
    assert [each["user"]["id"] for each in arrived(1)] == [code.id]
    let_go.set()
    sender.join(1)
    assert not sender.is_alive()
