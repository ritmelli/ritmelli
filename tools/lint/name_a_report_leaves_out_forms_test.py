from pathlib import Path

import name_a_report_leaves_out as rule
import pytest
from name_a_report_leaves_out_test import hits

CONSTANTS = """\
NAME = "planted-watch"
ROUND: Final = "planted-round"
MODE = "--planted"
MODES = {MODE: NAME}
Thread(target=watch, name=NAME, daemon=True).start()
fault(error, ROUND, expected=True)
"""
NOT_READ = """\
def start(work: Callable[[], None], where: str) -> None:
    Thread(target=work).start()
    Thread(target=start, name=f"planted-{where}").start()
    diagnostics.fault(error, where)
    dump.fault("planted")
    Part(target=start)
    Part(target=self.planted, name="planted")


class Planted:
    def work(self) -> None: ...


MODES = {"planted": "planted"}
"""
ERRORS = """\
class Planted(Exception): ...
class Setup(NamedTuple): ...
"""


def test_a_name_that_a_constant_of_the_module_holds_is_read() -> None:
    assert hits("src/ritmelli/health/watch.py", CONSTANTS) == [
        (4, rule.MESSAGE.format("planted-watch", rule.PROCESSES)),
        (5, rule.MESSAGE.format("planted-watch", rule.PLACES)),
        (6, rule.MESSAGE.format("planted-round", rule.PLACES)),
    ]


def test_a_name_built_as_the_app_runs_and_a_call_of_another_kind_pass() -> None:
    assert hits("src/ritmelli/app.py", NOT_READ) == []


def test_a_thread_with_none_for_a_name_takes_the_one_of_its_method() -> None:
    found = [(1, rule.MESSAGE.format("planted", rule.PLACES))]
    source = "Thread(target=self.planted, name=None)"
    assert hits("src/ritmelli/app.py", source) == found


@pytest.mark.parametrize("where", rule.LISTS)
def test_a_list_with_a_type_gives_the_names_of_its_value_alone(
    where: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, file = where.split(" of ")
    path = tmp_path / "src/ritmelli" / file
    path.parent.mkdir(parents=True)
    path.write_text(f"{name}: list[Literal['typed']] = ['planted']\n", "utf-8")
    monkeypatch.setattr(rule, "ROOT", tmp_path)
    assert rule.listed(where) == {"", "planted"}


def test_an_error_counts_only_in_a_module_that_runs_in_a_child() -> None:
    found = [(1, rule.MESSAGE.format("Planted", rule.TYPES))]
    for file in ("analysis/child.py", "onnx/session.py"):
        assert hits(f"src/ritmelli/ports/{file}", ERRORS) == found
    assert hits("src/ritmelli/update/verify.py", ERRORS) == found
    assert hits("src/ritmelli/machine/mic_setup.py", ERRORS) == []


def test_a_test_and_a_file_out_of_the_app_pass() -> None:
    assert hits("src/ritmelli/health/watch_test.py", CONSTANTS) == []
    assert hits("tools/watch.py", CONSTANTS) == []
