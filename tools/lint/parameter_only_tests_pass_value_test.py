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


def shadow() -> None:
    send = 1


send(None, True, False, win32.CONST_2, http_local.OK)
"""
DYNAMIC = """\
def send(
    a: object = 0,
    b: object = 0,
    c: object = 0,
    d: object = 0,
    e: object = 0,
    f: object = 0,
    g: object = 0,
    h: object = 0,
) -> None:
    ...


send(None1, _val, Foo.BAR, foo.bar, foo.BAR(), foo.BAR.baz(), get().foo.BAR, RATE)
"""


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
