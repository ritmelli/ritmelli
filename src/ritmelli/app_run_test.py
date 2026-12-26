import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli import app
from ritmelli.diagnostics.calls import Record
from ritmelli.machine import single_instance
from ritmelli.storage.legacy import folder
from ritmelli.transports.run_journal_test import told


@pytest.fixture
def second(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    asked: list[object] = []

    def claim(name: str, /) -> None:
        asked.append(name)

    def bring_forward(port: int, /) -> bool:
        asked.append(port)
        return True

    def served(port: int, /) -> None:
        raise AssertionError(f"a second app served on port {port}")

    monkeypatch.setattr("ritmelli.machine.single_instance.claim", claim)
    monkeypatch.setattr("ritmelli.machine.single_instance.bring_forward", bring_forward)
    monkeypatch.setattr("ritmelli.transports.run.served", served)
    monkeypatch.setattr("webbrowser.open", asked.append)
    return asked


@pytest.fixture
def broken(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """A module that transports.run needs, and that does not import."""
    name = "ritmelli.ports.graphics.run"
    for each in ("ritmelli.transports.run", name):
        monkeypatch.delitem(sys.modules, each, raising=False)
        monkeypatch.delattr(each, raising=False)
    monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    return name


def test_run_with_an_argument_exits_with_2_and_says_so(
    second: list[object], capsys: pytest.CaptureFixture[str]
) -> None:
    assert app.main(["--run", "x"]) == 2
    assert (capsys.readouterr().err, second) == ("--run takes no argument\n", [])


def test_a_second_run_asks_the_lock_and_the_port_of_v0_7_0(
    second: list[object],
) -> None:
    assert app.main(["--run"]) == 0
    assert second == [r"Local\Ritmelli-8799", 8799]


def test_with_no_argument_the_exe_runs_the_app_as_the_shortcut_does(
    second: list[object],
) -> None:
    assert app.main([]) == 0
    assert second == [r"Local\Ritmelli-8799", 8799]


def test_an_app_that_does_not_import_records_where_and_then_lets_the_lock_go(
    broken: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = list[Record]()
    held = Mock()
    held.release.side_effect = lambda: kept.extend(told(tmp_path))
    locks = {single_instance.INSTANCE: held}
    monkeypatch.setattr(single_instance, "claim", locks.get)
    with pytest.raises(ImportError) as raised:
        app.main([])
    [start, fault, end] = kept
    last = fault["fault"]["frames"][-1]
    assert raised.value.name == broken
    assert (start["kind"], end["kind"], end["cause"]) == ("start", "end", "fault")
    assert (fault["where"], last["file"]) == ("main", "transports/run.py")


@pytest.mark.parametrize("answer", [None, OSError()])
def test_an_app_that_does_not_get_the_lock_breaks_the_same_and_records_nothing(
    answer: OSError | None,
    broken: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(single_instance, "claim", Mock(side_effect=[answer]))
    with pytest.raises(ImportError) as raised:
        app.main([])
    assert (raised.value.name, [*tmp_path.iterdir()]) == (broken, [])
