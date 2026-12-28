import hashlib
import json
import tempfile
from pathlib import Path
from threading import Event
from typing import cast
from unittest import mock

import pytest

from ritmelli.diagnostics import calls
from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath import updater
from ritmelli.machine.aftermath.readers import Opening, Retry, readers
from ritmelli.machine.installed import UPDATE_FOLDER
from ritmelli.ports.process.run import spawn_detached
from ritmelli.update import client, download, run_state
from ritmelli.update.client_test import Fake, Served, publish, run


class Pc:
    def __init__(self, app: Path, recorded: Told, /) -> None:
        self.opening, self.recorded = Opening(app, Event()), recorded
        self.folder, self.version = app / UPDATE_FOLDER, "1.10.1"
        self.folder.mkdir()
        self.installed = app / "_internal/version.txt"
        self.installed.parent.mkdir()
        self.bookmark: Json = None

    def read(self, state: dict[str, object]) -> None:
        if self.version:
            self.installed.write_text(self.version, "utf-8")
        else:
            self.installed.unlink(missing_ok=True)
        data = json.dumps(state).encode()
        digest = hashlib.sha256(data).hexdigest()
        (self.folder / run_state.NAME).write_bytes(data)
        self.recorded.clear()
        with mock.patch.object(updater.json, "loads", wraps=json.loads) as parsed:
            for turn in range(2):
                before = len(self.recorded)
                kept = readers["updater"](self.opening, self.bookmark)
                assert not isinstance(kept, Retry)
                self.bookmark = kept
                assert kept == digest
                if turn:
                    assert len(self.recorded) == before
        parsed.assert_called_once()

    def told(self, state: dict[str, object], where: str, error: str) -> None:
        self.read(state)
        [found] = self.recorded
        assert (found["process"], found["where"]) == ("updater", where)
        assert found["fault"]["type"] == error
        own = {"at", "up", "process"}
        assert {k: v for k, v in found.items() if k not in own} == state["fault"]


@pytest.fixture
def pc(tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Pc:
    monkeypatch.setattr(calls, "AGAIN_S", 0.0)
    return Pc(tmp_path, recorded)


def unwritten(folder: Path, writes: int, failures: int = 1) -> dict[str, object]:
    """What a round leaves when it cannot write the state after some writes."""
    errors = [OSError(28, "x") for _ in range(failures)]
    answers = [*[mock.DEFAULT] * writes, *errors, mock.DEFAULT]
    with mock.patch("tempfile.mkstemp", wraps=tempfile.mkstemp, side_effect=answers):
        return run(folder)[0]


def refused_launch(folder: Path) -> tuple[dict[str, object], dict[str, object]]:
    """A refusal, then one the task cannot even log and the app has to save."""
    machine = Fake()
    with (
        mock.patch.object(machine, "launch", spawn_detached),
        mock.patch("ritmelli.ports.process.run.subprocess") as process,
    ):
        process.Popen.side_effect = OSError
        refused, _ = run(folder, machine)
        lines = [None, PermissionError(13, "x")]
        with mock.patch.object(client, "print", create=True, side_effect=lines):
            with pytest.raises(PermissionError) as denied:
                run(folder, machine)
    run_state.write(folder, client.failure(denied.value))
    return refused, run_state.read(folder)


def unreadable_setup(folder: Path) -> dict[str, object]:
    reads = [mock.DEFAULT, PermissionError(13, "x")]
    with mock.patch(
        "hashlib.file_digest", wraps=hashlib.file_digest, side_effect=reads
    ):
        recheck, machine = run(folder)
    assert not machine.started
    return recheck


def test_what_failed_about_a_version_the_app_already_reached_is_past(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    publish(pc.version)
    monkeypatch.setattr(download, "RETRY_WAITS_S", (0,))
    with monkeypatch.context() as patch:
        patch.setitem(Served.files, "/setup.exe", b"")
        short, _ = run(pc.folder)
        patch.delitem(Served.files, "/setup.exe")
        failed, _ = run(pc.folder)
        full = OSError(28, "x")
        with mock.patch.object(download, "print", create=True, side_effect=full):
            retry_log, _ = run(pc.folder)
        patch.delitem(Served.files, "/manifest.json")
        check, _ = run(pc.folder)
    direct = unwritten(pc.folder, 0)
    monkeypatch.setattr(download, "CHUNK", 4096)
    monkeypatch.setattr(client, "PROGRESS_EVERY_S", 0)
    progress = unwritten(pc.folder, 1, len(download.RETRY_WAITS_S) + 2)
    refused, on_refusal = refused_launch(pc.folder)
    recheck = unreadable_setup(pc.folder)
    started = unwritten(pc.folder, 2)
    lines = [None, OSError(), None]
    with mock.patch.object(client, "print", create=True, side_effect=lines):
        log, machine = run(pc.folder)
    assert len(machine.started) == 1
    with mock.patch.object(Fake, "alive", side_effect=OSError):
        unseen, _ = run(pc.folder)
    with mock.patch.object(Path, "read_bytes", side_effect=PermissionError(13, "x")):
        pc.told(failed, "download", "OSError")
    pc.told(check, "check", "HTTPError")
    for state in (direct, progress, retry_log):
        pc.told(state, "download", "OSError")
    for state in (recheck, on_refusal):
        pc.told(state, "round", "PermissionError")
    for state in (started, log, unseen):
        pc.told(state, "round", "OSError")
    for pc.version in ("1.2.1", "1.10.0", "", "2.0", "\uff12.0.0"):
        pc.told(failed, "download", "OSError")
        pc.told(refused, "round", "OSError")
    for pc.version in ("1.10.1", "2.0.0"):
        for state in (failed, short, refused):
            pc.read(state)
            assert not pc.recorded
    for offer in (None, {"versao": "1.2"}, {"versao": 1}):
        pc.told({**failed, "nova": offer}, "download", "OSError")
    fault = cast(dict[str, object], failed["fault"])
    with pytest.raises(ValueError):
        pc.read({**failed, "fault": {**fault, "opens": "yes"}})
