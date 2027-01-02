import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from ritmelli.kernel import Effect, Emit
from ritmelli.kernel.effect import Executor
from ritmelli.kernel.keeper import Keeper
from ritmelli.reports import consent
from ritmelli.reports import start as reports
from ritmelli.reports.installation import Installation
from ritmelli.sources import children
from ritmelli.sources.effects import SearchTracks
from ritmelli.storage.legacy import folder
from ritmelli.transports import run
from ritmelli.transports.run_data_test import sent
from ritmelli.transports.run_test import cold, quiet


def test_closing_cuts_a_search_that_still_waits(
    tmp_path: Path, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    asking, released = threading.Event(), threading.Event()
    request.addfinalizer(released.set)
    real_mixed = run.mixed_executors

    def search(_effect: SearchTracks, _emit: Emit, /) -> None:
        asking.set()
        released.wait(5)

    def mixed() -> dict[type[Effect], Executor]:
        made = real_mixed()
        return {**made, SearchTracks: made[SearchTracks]._replace(run=search)}

    monkeypatch.setattr(run, "mixed_executors", mixed)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    running = run.served(0, None)
    waiting = sent(f"127.0.0.1:{running.port}", "search", {"text": "vela"})
    assert asking.wait(1)
    began = time.monotonic()
    running.close()
    assert time.monotonic() - began < 1
    with pytest.raises(ConnectionError):
        waiting.getresponse()


def test_the_reports_are_ready_before_the_sound_start_before_the_page_and_stop_in_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    happened, real_stop = list[object](), Keeper.stop
    before = set(threading.enumerate())
    reports_folder = tmp_path / "Ritmelli" / "reports"
    (kept := Installation(reports_folder)).draw(lambda: True)

    def ready(_keeper: Keeper, code: Installation, *given: object) -> str:
        happened.append((code.id, *given))
        return "the sender"

    def start(_keeper: Keeper, sender: object) -> Callable[[], None]:
        opened = set(threading.enumerate()) - before
        served = any("run_until_complete" in each.name for each in opened)
        happened.append(f"{sender} started, page served: {served}")
        return lambda: happened.append("reports stopped")

    def stop(keeper: Keeper) -> None:
        real_stop(keeper)
        happened.append("keeper stopped")

    monkeypatch.setattr(reports, "ready", ready)
    monkeypatch.setattr(reports, "start", start)
    monkeypatch.setattr(Keeper, "stop", stop)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, happened)
    run.served(0, None).close()
    given = (kept.id, consent.text(run.ui_folder()), reports_folder)
    opened = [given, "sound started", "the sender started, page served: False"]
    stopped = ["keeper stopped", "reports stopped", "sound stopped"]
    assert happened == [*opened, *stopped]
