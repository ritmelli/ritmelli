from pathlib import Path

import parameter_only_tests_pass as rule
import pytest
from parameter_only_tests_pass_test import PASSES, hits

RESAMPLE = 'def resample(rate: str = "44k") -> None:\n    ...\n\n\nresample("48k")\n'
FIXED = """\
def send(
    a: object = 0, b: object = 0, c: object = 0, d: object = 0, e: object = 0
) -> None:
    ...


def shadow(self: object) -> None:
    send = self.box.send


send(None, True, False, win32.CONST_2, http_local.OK)
"""
DYNAMIC = """\
def send(a: object = 0, b: object = 0, c: object = 0) -> None:
    ...


send(foo.BAR(), foo.BAR.baz(), get().foo.BAR)
"""
THROUGH_THE_PACKAGE = {
    "src/ritmelli/diagnostics/stall.py": (
        "def stall(rule: str, /, *, job: str | None = None) -> bool:\n    ...\n"
    ),
    "src/ritmelli/machine/watch/jobs.py": """\
from ritmelli import diagnostics


def tell(job: Job) -> bool:
    return diagnostics.stall("stall.box", job=job.name)
""",
    "src/ritmelli/diagnostics/crash.py": (
        "def crash(process: str, module: Module | None, /) -> None:\n    ...\n"
    ),
    "src/ritmelli/machine/aftermath/crashes.py": """\
from ritmelli import diagnostics


def tell(process: str) -> None:
    diagnostics.crash(process, None)
""",
    "src/ritmelli/diagnostics/crash_test.py": """\
from ritmelli.diagnostics import crash


def test_a_crash_names_its_module(module: Module) -> None:
    crash("filter", module)
""",
}


def test_a_text_with_a_letter_after_a_digit_is_a_value_and_not_a_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = rule.SAY.format(rule.WHO[0], "rate", "resample", "'48k'")
    found = hits(tmp_path, {"src/ritmelli/audio/resample.py": RESAMPLE}, monkeypatch)
    assert found == [f"src/ritmelli/audio/resample.py:1: {said}"]


def test_none_booleans_count_as_fixed_while_variable_expressions_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {"src/ritmelli/audio/fixed.py": FIXED}
    pairs = (
        ("a", "None"),
        ("b", "True"),
        ("c", "False"),
        ("d", "win32.CONST_2"),
        ("e", "http_local.OK"),
    )
    expected = [
        f"src/ritmelli/audio/fixed.py:2: {rule.SAY.format(rule.WHO[0], p, 'send', v)}"
        for p, v in pairs
    ]
    other = {"src/ritmelli/audio/dyn.py": DYNAMIC}
    assert hits(tmp_path / "a", files, monkeypatch) == expected
    assert hits(tmp_path / "b", other, monkeypatch) == []


def test_what_it_cannot_see_and_a_value_a_call_changes_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert hits(tmp_path, PASSES, monkeypatch) == []


def test_a_call_through_the_package_that_exports_the_function_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = rule.SAY.format(rule.WHO[1], "module", "crash", "None")
    found = hits(tmp_path, THROUGH_THE_PACKAGE, monkeypatch)
    assert found == [f"src/ritmelli/diagnostics/crash.py:1: {said}"]
