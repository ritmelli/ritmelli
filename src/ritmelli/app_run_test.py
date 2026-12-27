import sys
from pathlib import Path
from unittest.mock import PropertyMock

import pytest

from ritmelli import app
from ritmelli.storage.legacy import folder
from ritmelli.transports import link, run, run_journal
from ritmelli.transports.link_test import LINK
from ritmelli.transports.run_journal_test import BUILT
from ritmelli.transports.unopened_test import Lock
from ritmelli.transports.unopened_test import lock as lock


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


@pytest.fixture(params=[RuntimeError, ImportError, OSError])
def broken(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Exception:
    """What a library that transports.run needs raises as it loads."""
    error = request.param("the library does not load")
    library = type("Library", (), {"web": PropertyMock(side_effect=error)})()
    for module in (run, link):
        monkeypatch.delitem(sys.modules, module.__name__)
        monkeypatch.delattr(module.__name__)
    monkeypatch.setitem(sys.modules, "aiohttp", library)
    return error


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


@pytest.mark.parametrize(
    ("argv", "name"), [([], folder.NEW), (["--link", LINK], folder.OLD)]
)
def test_an_app_that_does_not_import_records_where_and_then_lets_the_lock_go(
    argv: list[str],
    name: str,
    broken: Exception,
    lock: Lock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    records = tmp_path / name / folder.LIBRARY
    records.mkdir(parents=True)
    (records / "library.json").write_text('["a record"]', encoding="utf-8")
    monkeypatch.setattr(run_journal, "build", lambda: BUILT)
    with pytest.raises(type(broken)) as raised:
        app.main(argv)
    assert (raised.value, lock.free.wait(1)) == (broken, True)
    [start, fault, end] = lock.kept
    ours = [each["file"] for each in fault["fault"]["frames"] if each["ours"]]
    assert (start["commit"], end["cause"]) == (BUILT.commit, "fault")
    assert (fault["where"], fault["fault"]["type"]) == ("main", type(broken).__name__)
    assert ours[-1] == "transports/run.py"
    assert [each.name for each in tmp_path.iterdir()] == [name]
