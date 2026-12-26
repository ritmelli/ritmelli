import ast
from pathlib import Path

import pytest
import table_column_with_one_value as rule

LAPS = """\
def test_a_dry_out_counts_only_for_the_readers_served_the_lap_before() -> None:
    ring = Fake(5)
    bench = Bench(Opener(ring))
    for now, owners, waiting, level in [
        (0.0, (5,), 0, 0.1),
        (0.25, (5,), 0, 0.1),
        (0.5, (5, 6), 0, 0.1),
        (0.75, (), 0, 0.1),
        (1.0, (5, 6), 0, 0.1),
    ]:
        ring.owners, ring.waiting, bench.levels.now["out"] = owners, waiting, level
        bench.lap.run(now)
"""
DOWNLOADS = """\
@pytest.mark.parametrize(
    ("download", "deck"),
    (
        (replace(RUNNING, status="done"), LOADING),
        (replace(RUNNING, id="youtube:ccccccccccc"), LOADING),
    ),
)
def test_a_deck_with_no_download_of_its_video_running_says_why(
    download: Download, deck: PlaybackState
) -> None:
    library = State().put(LibraryState(downloads=(download,)))
"""
OCCURRENCES = {
    "#517": (LAPS, 4, {"waiting": "0", "level": "0.1"}),
    "#1719": (DOWNLOADS, 1, {"deck": "LOADING"}),
}
NAMES_IN_ONE_TEXT = """\
each = pytest.mark.parametrize("a, b", argvalues=[(1, "\u3042"), (3, "\u3042")])
"""
EVERY_COLUMN_VARIES = """\
@pytest.mark.parametrize(("a", "b"), [(1, 2), (1, 3), (4, 3)])
def test_a_and_b(a: int, b: int) -> None: ...
"""
SKIPPED = """\
parametrize(("a",), [(1,), (1,)])
parametrize(("a", "b"), [(1, 2)])
parametrize(("a", "b"), [(1, 2), (1, 3, 4)])
parametrize(("a", "b"), {(1, 2), (1, 3)})
parametrize(("a", "b"), [pytest.param(1, 2), pytest.param(1, 3)])
product(("a", "b"), [(1, 2), (1, 3)])
"""


def hits(source: str, path: str = "src/a_test.py") -> list[tuple[int, str]]:
    return rule.check(Path(path), ast.parse(source), source)


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_each_occurrence_fails_at_the_line_of_its_table(pr: str) -> None:
    source, line, columns = OCCURRENCES[pr]
    assert [(n, text.split(" in every row")[0]) for n, text in hits(source)] == [
        (line, f"the column {name} of this table is {value}")
        for name, value in columns.items()
    ]


def test_a_message_names_the_column_with_no_space_and_the_value_in_ascii() -> None:
    assert hits(NAMES_IN_ONE_TEXT) == [(1, rule.MESSAGE.format("b", r"'\u3042'"))]


def test_a_table_where_every_column_varies_passes() -> None:
    assert hits(EVERY_COLUMN_VARIES) == []


def test_a_form_the_rule_does_not_read_passes() -> None:
    assert hits(SKIPPED) == []


def test_a_file_that_pytest_does_not_collect_passes() -> None:
    assert hits(LAPS, "src/a.py") == []
