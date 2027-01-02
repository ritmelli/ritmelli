import json
import os
import sys
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.aftermath import updater_failing
from ritmelli.machine.aftermath.start_test import opened
from ritmelli.machine.build_test import COMMIT
from ritmelli.reports.allowlist_test import SECRETS
from ritmelli.update import client, client_test, run_state
from ritmelli.update.client_test import NEW, NEXT, SETUP, VERSION, Fake, publish, run
from ritmelli.update.keys import KEYS

TENTH = "0.900.10"
BEGAN = datetime.fromisoformat("2100-01-01")
CHECK = "check"
DOWNLOAD = "download"
ROUND = "round"

type Seen = list[str | tuple[int, int]]


def acting(**steps: object) -> Fake:
    """A machine where each step raises the error or acts as the function."""
    machine = Fake()
    vars(machine).update({k: mock.Mock(side_effect=act) for k, act in steps.items()})
    return machine


class Pc:
    """The update task runs real rounds, and the app of a version opens on what they
    leave. No program answers for a setup: one goes well when the version changes."""

    def __init__(self, app: Path, told: Told, patch: pytest.MonkeyPatch) -> None:
        self.app, self.told, self.patch = app, told, patch
        self.folder = app / "atualizacao"
        (app / "_internal").mkdir(parents=True)
        (app / "_internal/commit.txt").write_text(COMMIT, "ascii")
        patch.setattr(sys, "frozen", True, raising=False)
        patch.setattr(client, "CLOSE_WAIT_S", 0.0)
        self.gets(VERSION)

    def gets(self, version: str) -> None:
        self.patch.setattr(client_test, "VERSION", version)
        (self.app / "_internal/version.txt").write_text(version, "ascii")

    def round(
        self,
        day: float,
        machine: Fake | None = None,
        keys: Mapping[int, str] | None = None,
    ) -> list[bytes]:
        """Each state that it writes, the last one the one it leaves."""
        writes, states = run_state.write, list[bytes]()
        stamp = (BEGAN + timedelta(days=day)).isoformat()

        def write(folder: Path, changes: Mapping[str, object]) -> None:
            writes(folder, changes)
            states.append((folder / run_state.NAME).read_bytes())

        with pytest.MonkeyPatch.context() as patch:
            clock = mock.Mock(strftime=mock.Mock(return_value=stamp))
            patch.setattr(run_state, "time", clock)
            patch.setattr(run_state, "write", write)
            run(self.folder, machine, keys)
        return states

    def swaps(self) -> bool:
        """The setup changes after its check."""
        for setup in self.folder.glob("Ritmelli-*"):
            setup.write_bytes(SETUP[1:])
        return False

    def refused(self, day: float) -> list[bytes]:
        return self.round(day, keys=KEYS)

    def sees(self, *states: bytes | None) -> Seen:
        """The place of each error that one opening of the app tells, and the days and
        the setups of each `updater.failing`."""
        self.told.clear()
        opened(self.app, *states)
        seen: Seen = []
        for each in self.told:
            if each["kind"] == "fault":
                seen.append(each["where"])
            else:
                assert each["code"] == "updater.failing"
                seen.append((each["numbers"]["days"], each["numbers"]["setups_failed"]))
        return seen


@pytest.fixture
def pc(tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Pc:
    return Pc(tmp_path, recorded, monkeypatch)


def test_the_days_go_from_the_first_failed_round_to_one_that_goes_well(pc: Pc) -> None:
    """v0.7.0 leaves only the text of an error."""
    old = {"estado": "parado", "erro": "x", "quando": BEGAN.isoformat()}
    assert pc.sees(json.dumps(old).encode()) == [(0, 0)]
    publish(sha256="0" * 64)
    first = pc.refused(0)
    with mock.patch.object(updater_failing, "json", wraps=json) as decoder:
        assert pc.sees(*first, *first) == [CHECK, (0, 0)]
    decoder.loads.assert_called_once()
    assert pc.sees(*first, None, b"{") == ["aftermath.updater"]
    with mock.patch.object(sys, "frozen", False):
        assert pc.sees(*pc.refused(0.5)) == [CHECK]
    assert pc.sees(*pc.refused(0.9)) == [CHECK, (0, 0)]
    assert pc.sees(*pc.round(3)) == [DOWNLOAD, (3, 0)]
    clock_set_back = pc.refused(-2)
    assert pc.sees(*clock_set_back) == [CHECK, (0, 0)]
    assert pc.sees(*pc.refused(1)) == [CHECK, (3, 0)]
    publish()
    assert pc.sees(*pc.round(2, Fake(open=True))) == []
    assert pc.sees(*pc.refused(4)) == [CHECK, (0, 0)]
    publish(VERSION)
    assert pc.sees(*pc.round(5)) == []
    assert pc.sees(*pc.refused(6)) == [CHECK, (0, 0)]
    pc.gets(NEW)
    assert pc.sees((pc.folder / run_state.NAME).read_bytes()) == []
    assert pc.sees(*pc.refused(8)) == [CHECK, (2, 0)]
    publish(TENTH, sha256="0" * 64)
    assert pc.sees(*pc.round(9)) == [DOWNLOAD, (3, 0)]
    pc.gets(NEXT)
    assert pc.sees(*pc.round(10)) == [DOWNLOAD, (4, 0)]


def test_a_setup_that_ended_without_its_version_is_told_once_and_the_days_go_on(
    pc: Pc,
) -> None:
    waits = Fake(open=True)
    publish()
    assert pc.sees(*pc.refused(0)) == [CHECK, (0, 0)]
    assert pc.sees(pc.round(1)[-1]) == []
    publish(NEXT)
    assert pc.sees(*pc.round(2, waits)) == [(2, 1)]
    assert pc.sees(*pc.round(3)) == []
    assert pc.sees(pc.round(4, waits)[-1]) == [(0, 2)]
    assert pc.sees(*pc.round(5, waits)) == []
    assert pc.sees(*pc.refused(6)) == [CHECK, (2, 2)]
    assert pc.sees(*pc.round(7)) == []
    publish(TENTH)
    assert pc.sees(pc.round(8, waits)[-1]) == [(4, 3)]
    publish(NEXT)
    assert pc.sees(*pc.round(9)) == [(0, 3)]
    publish(TENTH)
    assert pc.sees(*pc.round(10, waits)) == []
    assert pc.sees(*pc.refused(11)) == [CHECK, (0, 3)]
    pc.gets(NEW)
    publish(NEW)
    assert pc.sees(*pc.round(12)) == []
    publish(TENTH)
    assert pc.sees(pc.round(13, acting(launch=OSError))[-1]) == [ROUND, (0, 2)]
    assert pc.sees(*pc.round(14, waits)) == []
    publish("0.900.11")
    assert pc.sees(pc.round(15, acting(app_open=pc.swaps))[-1]) == [(2, 2)]
    assert pc.sees(*pc.round(16, waits)) == []
    assert pc.sees(pc.round(17)[-1]) == []
    assert pc.sees(*pc.refused(18)) == [(5, 3), CHECK, (5, 3)]
    publish("0.900.12")
    assert pc.sees(*pc.round(19, waits)) == []
    assert pc.sees(*pc.refused(20)) == [CHECK, (0, 3)]


def test_a_failure_about_a_version_is_past_once_the_app_has_it(
    tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The person runs the setup by hand, before or after the app saw the failure."""

    def download(task: Pc) -> bytes:
        publish(sha256="0" * 64)
        return task.round(0)[-1]

    def gives_up(task: Pc) -> bytes:
        return [task.round(0) for _ in range(3)][-1][-1]

    def gives_up_a_version_that_came_back(task: Pc) -> bytes:
        gives_up(task)
        publish(VERSION)
        task.round(0)
        publish()
        return task.round(0)[-1]

    cases: dict[Callable[[Pc], bytes], Seen] = {
        download: [DOWNLOAD, (0, 0)],
        lambda task: task.round(0, acting(launch=OSError))[-1]: [ROUND, (0, 0)],
        lambda task: task.round(0, acting(app_open=task.swaps))[-1]: [(0, 0)],
        gives_up: [(0, 2)],
        gives_up_a_version_that_came_back: [(0, 2)],
    }
    for number, (fails, seen) in enumerate(cases.items()):
        for saw_it in (True, False):
            publish()
            each = Pc(tmp_path / f"{number}{saw_it}", recorded, monkeypatch)
            left = fails(each)
            assert not saw_it or each.sees(left) == seen
            each.gets(NEW)
            assert each.sees(left) == []
            publish(NEXT, sha256="0" * 64)
            assert each.sees(*each.round(3)) == [DOWNLOAD, (0, 0)]
            assert each.sees(*each.refused(4)) == [CHECK, (1, 0)]


def test_a_round_that_breaks_after_an_update_is_told_with_the_wanted_version_installed(
    pc: Pc,
) -> None:
    publish()
    pc.round(0)
    pc.gets(NEW)
    assert pc.sees(*pc.round(1, acting(alive=OSError))) == [ROUND, (0, 0)]
    pc.gets(NEXT)
    publish(TENTH)
    refused = mock.Mock(wraps=os.replace, side_effect=[OSError, mock.DEFAULT])
    with mock.patch.object(os, "replace", refused):
        left = pc.round(2)
    assert pc.sees(*left) == [DOWNLOAD, (1, 0)]


def test_a_newer_version_given_up_tells_its_setups_with_the_wanted_version_installed(
    pc: Pc,
) -> None:
    publish(TENTH)
    for _ in range(3):
        pc.round(0)
    publish()
    pc.round(0, Fake(open=True))
    pc.gets(NEW)
    publish(TENTH)
    assert pc.sees(*pc.round(1)) == [(0, 2)]
    assert pc.sees(*pc.round(2)) == []
    assert pc.sees(*pc.refused(3)) == [CHECK, (2, 2)]


def test_a_setup_that_fails_after_an_update_cleared_the_counts_is_another_one(
    pc: Pc,
) -> None:
    publish(NEXT)
    pc.round(0)
    publish()
    assert pc.sees(pc.round(1)[-1]) == [(0, 1)]
    pc.gets(NEW)
    publish(NEXT)
    pc.round(2)
    assert pc.sees(pc.round(5)[-1]) == [(0, 1)]
    bookmarks = pc.app / "data/logs/aftermath.json"
    damaged = bookmarks.read_text("utf-8").replace(NEW, "0.900x2")
    bookmarks.write_text(damaged, "utf-8")
    kept = json.loads(pc.round(6)[-1]) | {"instalada": " ".join(SECRETS)}
    assert pc.sees(json.dumps(kept).encode()) == [(1, 2)]
    assert not [each for each in SECRETS if each in bookmarks.read_text("utf-8")]
    bookmarks.write_text('{"updater_failing": [1, 2]}\n', "utf-8")
    assert pc.sees(*pc.round(7)) == [(0, 2)]
