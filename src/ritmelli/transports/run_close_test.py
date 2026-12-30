import ssl
import threading
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.kernel import Effect, Emit
from ritmelli.kernel.effect import Executor
from ritmelli.kernel.keeper import Keeper
from ritmelli.ports.http.run import tls
from ritmelli.reports import consent, post
from ritmelli.reports import start as reports
from ritmelli.reports.post import Answer, Server
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.sender import NAME, Sender
from ritmelli.reports.spool import Spool
from ritmelli.reports.spool_test import names
from ritmelli.reports.start_test import BUILT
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
    running = run.served(0)
    waiting = sent(f"127.0.0.1:{running.port}", "search", {"text": "vela"})
    assert asking.wait(1)
    began = time.monotonic()
    running.close()
    assert time.monotonic() - began < 1
    with pytest.raises(ConnectionError):
        waiting.getresponse()


def test_the_certificates_come_before_the_sound_and_closing_leaves_a_hung_post_behind(
    tmp_path: Path, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    asking, released = threading.Event(), threading.Event()
    request.addfinalizer(released.set)
    happened, before = list[object](), set(threading.enumerate())
    real_keeper_stop, real_sender_stop = Keeper.stop, Sender.stop

    def read() -> ssl.SSLContext:
        happened.append("certificates read")
        return tls()

    def hung(*_: object) -> Answer:
        asking.set()
        released.wait(5)
        return Answer(None, 0.0)

    def stop_keeper(keeper: Keeper) -> None:
        real_keeper_stop(keeper)
        happened.append("keeper stopped")

    def stop_sender(sender: Sender) -> None:
        happened.append("sender stopped")
        real_sender_stop(sender)

    monkeypatch.setattr(Keeper, "stop", stop_keeper)
    monkeypatch.setattr(Sender, "stop", stop_sender)
    monkeypatch.setattr(consent, "text", Mock(return_value="3"))
    monkeypatch.setattr(reports, "build", lambda: BUILT)
    monkeypatch.setattr(post, "tls", read)
    monkeypatch.setattr(Server, "post", hung)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, happened)
    spool = Spool(tmp_path / "Ritmelli" / "reports")
    assert spool.put(REPORT | {"by_person": True, "installation": None})
    running = run.served(0)
    assert asking.wait(1)
    opened = set(threading.enumerate()) - before
    [thread] = [each for each in opened if each.name == NAME]
    began = time.monotonic()
    running.close()
    assert time.monotonic() - began < 1
    stopped = ["keeper stopped", "sender stopped", "sound stopped"]
    assert happened == ["certificates read", "sound started", *stopped]
    assert names(spool) == [REPORT["id"]]
    released.set()
    thread.join(1)
    assert not thread.is_alive()
