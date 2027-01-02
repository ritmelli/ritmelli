import ast
from pathlib import Path

import fake_refuses_a_call_by_its_position as rule
import pytest

OPENS = """\
opens = [*[mock.DEFAULT] * 2, PermissionError(13, "x"), *[mock.DEFAULT] * 4]
monkeypatch.setattr(io, "open", mock.Mock(wraps=io.open, side_effect=opens))
"""
SWAPS = """\
def test_a_result_that_cannot_be_saved_changes_nothing() -> None:
    swaps = [mock.DEFAULT, PermissionError(13, TEXT), mock.DEFAULT]
    with mock.patch.object(os, "replace", wraps=os.replace, side_effect=swaps):
        assert mic_setup.main(["instala-todos"]) == 0
"""
OCCURRENCES = {"#2504, #2556 and #2563": (OPENS, 1), "#2862": (SWAPS, 2)}
OTHER_FORMS = """\
swaps.side_effect = (DEFAULT, OSError)
swaps.side_effect = [swap, mock.DEFAULT, None, swap, client.UnsafeDownloadError("x")]
swaps.side_effect = [mock.DEFAULT, *[Exception] * 3]
"""
PASSES = """\
refused_once = Mock(wraps=disk.write_bytes, side_effect=[OSError, DEFAULT])
cases = [(mock.DEFAULT, 1), (OSError, 2)]
kept = [w.DEFAULTS, NO_DEFAULT, OSError]
told = [mock.DEFAULT, client.Errors, ExceptionGroup]
"""


def flagged(source: str) -> list[tuple[int, str]]:
    return rule.check(Path("src/a_test.py"), ast.parse(source), source)


@pytest.mark.parametrize("prs", OCCURRENCES)
def test_it_flags_each_occurrence_at_the_line_of_its_list(prs: str) -> None:
    source, line = OCCURRENCES[prs]
    assert flagged(source) == [(line, rule.MESSAGE)]


def test_it_flags_a_tuple_a_bare_name_and_an_error_repeated_or_of_a_module() -> None:
    assert [line for line, _ in flagged(OTHER_FORMS)] == [1, 2, 3]


def test_an_error_first_or_in_another_row_and_names_that_look_alike_pass() -> None:
    assert flagged(PASSES) == []
