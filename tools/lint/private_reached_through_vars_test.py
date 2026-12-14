import ast
from pathlib import Path

import private_reached_through_vars as rule
import pytest

OCCURRENCES = {
    "#967": (104, 'vars(run)["_attached"].deck = 1'),
    "#1483": (
        121,
        'assert freed.wait(1.0) and opened == [] and vars(keeper)["_emitted"] == {}',
    ),
}
THROUGH_DICT = 'state = keeper.__dict__["_now"]\n'
PUBLIC_OWN_OR_ANOTHER = """\
return [id(vars(event)["of"]) for event in events]
kept = vars(self)["_kept"], cls.__dict__["_made"], type(x).__dict__["__init__"]
kept = dict(row)["_id"], row.fields["_id"]
"""


def flagged(source: str) -> list[int]:
    found = rule.check(Path("src/ritmelli/a_test.py"), ast.parse(source), source)
    return [line for line, _ in found]


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_occurrence_at_its_line(pr: str) -> None:
    line, text = OCCURRENCES[pr]
    assert flagged("\n" * (line - 1) + text) == [line]


def test_a_private_key_of_a_dunder_dict_is_flagged() -> None:
    assert flagged(THROUGH_DICT) == [1]


def test_a_public_key_an_own_dict_a_dunder_or_another_mapping_passes() -> None:
    assert flagged(PUBLIC_OWN_OR_ANOTHER) == []
