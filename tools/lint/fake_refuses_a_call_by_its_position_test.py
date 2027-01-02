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
swaps.side_effect = [mock.DEFAULT, None, client.UnsafeDownloadError("x")]
swaps.side_effect = [mock.DEFAULT, *[Exception] * 3]
"""
PASSES = """\
refused_once = Mock(wraps=disk.write_bytes, side_effect=[OSError, DEFAULT])
reaches.side_effect = [*[mock.DEFAULT] * reached, *down]
swaps = mock.Mock(wraps=os.replace, side_effect=[*refused, *[mock.DEFAULT] * 5])
mute_of.side_effect = [None, OSError("no answer"), LookupError("it left")]
cases = [(mock.DEFAULT, 1), (OSError, 2)]
kept = [w.DEFAULTS, NO_DEFAULT, OSError]
told = [mock.DEFAULT, client.Errors, ExceptionGroup]
"""


def flagged(source: str, path: str = "src/a_test.py") -> list[tuple[int, str]]:
    return rule.check(Path(path), ast.parse(source), source)


@pytest.mark.parametrize("prs", OCCURRENCES)
def test_it_flags_each_occurrence_at_the_line_of_its_list(prs: str) -> None:
    source, line = OCCURRENCES[prs]
    assert flagged(source) == [(line, rule.MESSAGE)]


def test_it_flags_a_tuple_a_bare_name_and_an_error_repeated_or_of_a_module() -> None:
    assert [line for line, _ in flagged(OTHER_FORMS)] == [1, 2, 3]


def test_an_error_first_by_another_name_or_in_a_row_of_a_table_passes() -> None:
    assert flagged(PASSES) == []


def test_a_file_that_pytest_does_not_collect_passes() -> None:
    assert flagged(OPENS, "src/a.py") == []
