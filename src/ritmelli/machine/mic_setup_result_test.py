import json
import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NoReturn

import pytest

from ritmelli.diagnostics.calls import Record
from ritmelli.machine import (
    filter_dll,
    mic_check,
    mic_setup,
    mic_slots,
    protected_folder,
    tasks,
)
from ritmelli.machine.build_test import COMMIT
from ritmelli.machine.mic_check_test import functions
from ritmelli.machine.mic_setup_test import PC, REALTEK, UMC_IN, UMC_OUT
from ritmelli.machine.mic_setup_test import pc as pc
from ritmelli.machine.mic_slots_test import EP, EP2
from ritmelli.reports.allowlist_test import SECRETS

TEXT = " ".join(SECRETS)
MISSING = "FileNotFoundError"
NO_CHECK: Record = {"failed_microphones": 0, "silent_devices": None, "faults": []}
DID_NOT_OPEN: Record = {"where": "mic_check"}


@pytest.fixture
def kept(pc: PC, tmp_path: Path) -> Callable[[], Record]:
    """Reads the result that version 1.2.0 of the app left just now."""
    shipped = tmp_path / "_internal"
    shipped.mkdir()
    (shipped / "version.txt").write_text("1.2.0", "ascii")
    (shipped / "commit.txt").write_text(COMMIT, "ascii")

    def read() -> Record:
        text = (tmp_path / "microfone" / "result.json").read_text("ascii")
        assert not [secret for secret in SECRETS if secret in text]
        result = json.loads(text)
        age = datetime.now(UTC) - datetime.fromisoformat(result.pop("at"))
        assert timedelta() <= age < timedelta(minutes=1)
        assert result.pop("version") == "1.2.0"
        return result

    return read


def test_microphones_that_refuse_leave_their_count_and_the_error_of_the_first(
    kept: Callable[[], Record], pc: PC, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The result is there before a check stuck in a driver ends the process. The count
    stays when the audio service does not come back, which is then the error kept."""
    refusals = {EP: 5, EP2: 32}

    def put_on(endpoint: str) -> bool:
        if endpoint in refusals:
            refused = PermissionError(13, TEXT)
            refused.winerror = refusals[endpoint]
            raise refused
        return True

    found = [(endpoint, TEXT, TEXT) for endpoint in ("", *refusals)]
    monkeypatch.setattr(mic_slots, "microphones", lambda: found)
    monkeypatch.setattr(mic_slots, "put_on", put_on)
    monkeypatch.setattr(filter_dll, "restart", pc.record("restart", TEXT))
    report = mic_check.Report(TEXT, None, stuck=True, faults=(DID_NOT_OPEN,))
    monkeypatch.setattr(mic_check, "after_restart", lambda: report)
    left: list[Record] = []

    def end(code: int) -> None:
        left.append({"code": code, **kept()})

    monkeypatch.setattr(os, "_exit", end)
    mic_setup.main(["instala-todos"])
    [result] = left
    fault = result.pop("fault")
    assert result == {
        "code": 1,
        "by_task": True,
        "ended": True,
        "ok": False,
        "failed_microphones": 2,
        "silent_devices": None,
        "faults": [DID_NOT_OPEN],
    }
    assert (fault["where"], fault["opens"]) == ("mic_setup", True)
    assert fault["fault"]["type"] == "PermissionError"
    assert fault["fault"]["numbers"] == {"errno": 13, "winerror": 5}
    assert functions(fault) == ["_put_on_all", "put_on"]

    def no_audio(only_service: bool) -> NoReturn:
        raise OSError(TEXT)

    monkeypatch.setattr(filter_dll, "restart", no_audio)
    assert mic_setup.main(["instala-todos"]) == 1
    result = kept()
    assert (result["ok"], result["failed_microphones"]) == (False, 2)
    assert functions(result["fault"])[-1] == "no_audio"


def refuse(*_: object) -> tuple[int, str]:
    return 1, f"{TEXT}\r\n"


def no_dll(*_: object) -> NoReturn:
    raise FileNotFoundError(TEXT)


@pytest.mark.parametrize(
    ("module", "name", "fake", "error", "told"),
    [
        (tasks, "create", refuse, "Failed", f"couldn't create the task (1): {TEXT}"),
        (filter_dll, "place", no_dll, MISSING, f"{MISSING}: {TEXT}"),
    ],
)
def test_a_setup_that_stops_before_the_microphones_leaves_its_line(
    kept: Callable[[], Record],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    module: object,
    name: str,
    fake: Callable[..., object],
    error: str,
    told: str,
) -> None:
    monkeypatch.setattr(module, name, fake)
    for_the_setup = tmp_path / "microfone.json"
    arguments = ["instala-todos", "--tarefa", "--saida", str(for_the_setup)]
    assert mic_setup.main(arguments) == 1
    assert json.loads(for_the_setup.read_bytes()) == {"ok": False, "erro": told}
    result = kept()
    fault = result.pop("fault")
    assert result == {"by_task": False, "ended": True, "ok": False, **NO_CHECK}
    assert (fault["fault"]["type"], functions(fault)[0]) == (error, "_install")


def test_a_setup_that_ends_keeps_its_check_and_one_killed_halfway_did_not_end(
    kept: Callable[[], Record], pc: PC, monkeypatch: pytest.MonkeyPatch
) -> None:
    def killed(*_: object) -> NoReturn:
        raise SystemExit

    silent = [UMC_IN, UMC_OUT, REALTEK]
    report = mic_check.Report(TEXT, silent, faults=(DID_NOT_OPEN,))
    monkeypatch.setattr(filter_dll, "place", pc.record("place", True))
    monkeypatch.setattr(mic_check, "after_restart", lambda: report)
    assert mic_setup.main(["instala-todos"]) == 0
    assert kept() == {
        "by_task": True,
        "ended": True,
        "ok": True,
        "failed_microphones": 0,
        "silent_devices": 2,
        "faults": [DID_NOT_OPEN],
    }
    monkeypatch.setattr(filter_dll, "place", killed)
    with pytest.raises(SystemExit):
        mic_setup.main(["instala-todos"])
    assert kept() == {"by_task": True, "ended": False}


def test_nothing_is_saved_in_an_unprotected_folder_nor_by_the_remove(
    kept: Callable[[], Record], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert mic_setup.main(["remove"]) == 0
    monkeypatch.setattr(protected_folder, "unprotected_reason", lambda: "Users write")
    assert mic_setup.main(["remove"]) == 1
    assert mic_setup.main(["instala-todos"]) == 1
    assert not (tmp_path / "microfone").exists()


def test_a_result_that_cannot_be_saved_changes_nothing(
    kept: Callable[[], Record], tmp_path: Path
) -> None:
    in_the_way = tmp_path / "microfone" / "result.json"
    in_the_way.mkdir(parents=True)
    assert mic_setup.main(["instala-todos"]) == 0
    assert list(in_the_way.parent.iterdir()) == [in_the_way]
