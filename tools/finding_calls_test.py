from pathlib import Path

import finding
import pytest
from finding_test import ISSUES, FakeGh, record

OCCURRENCE = "<!-- occurrence pr={} file=src/a.py line=3 kind=rule -->"


def create(gh: FakeGh, *names: str) -> None:
    new = ("--label", "finding", "--body", OCCURRENCE.format(7))
    for name in names:
        gh("issue", "create", "--title", f"finding: {name}", *new)


def test_a_record_reads_once_and_only_the_first_finding_creates_the_labels(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gh = FakeGh()
    record(gh, tmp_path, name="dead-branch")
    record(gh, tmp_path)
    gh.issue |= {"state": "closed", "reason": "completed"}
    record(gh, tmp_path)
    first = ["api graphql", *["label create"] * 3, "issue create"]
    second = ["api graphql", "issue create"]
    back = ["api graphql", "issue reopen", "issue comment", "issue edit"]
    assert gh.calls == [*first, *second, *back]
    capsys.readouterr()
    record(gh, tmp_path, "--dry-run", name="long-lines")
    assert capsys.readouterr().out.startswith("would create issue finding: long-lines")


def test_250_findings_list_in_three_calls(capsys: pytest.CaptureFixture[str]) -> None:
    gh = FakeGh()
    names = [f"long-line-{number}" for number in range(100, 350)]
    create(gh, *names)
    gh.calls.clear()
    assert finding.main(["list"], gh) == 0
    assert gh.calls == ["api graphql"] * 3
    lines = [f"{name}  1 PR  {ISSUES}/{n}" for n, name in enumerate(names, 1)]
    assert capsys.readouterr().out.splitlines() == lines


def test_a_new_finding_the_search_does_not_see_yet_takes_the_occurrence(
    tmp_path: Path,
) -> None:
    gh = FakeGh()
    create(gh, *(f"dead-branch-{number}" for number in range(100)), "long-line")
    gh.unsearched = {101}
    record(gh, tmp_path, pr="8")
    assert len(gh.issues) == 101 and "pr=8 " in gh.issue["comments"][0]["body"]
    assert gh.issue["labels"] == ["finding", "promote"]


def test_a_finding_the_search_leaves_out_of_its_answer_takes_the_occurrence(
    tmp_path: Path,
) -> None:
    gh = FakeGh()
    create(gh, "long-line", *(f"long-line-{number}" for number in range(100)))
    record(gh, tmp_path, pr="8")
    assert len(gh.issues) == 101 and "pr=8 " in gh.issues[0]["comments"][0]["body"]


def test_a_name_that_starts_as_another_takes_only_its_own_occurrence(
    tmp_path: Path,
) -> None:
    gh = FakeGh()
    create(gh, "foo-bar-baz", "foo-bar")
    record(gh, tmp_path, name="foo-bar", pr="8")
    longer, shorter = gh.issues
    assert longer["comments"] == [] and longer["labels"] == ["finding"]
    assert "pr=8 " in shorter["comments"][0]["body"]


def test_past_100_comments_a_list_and_a_record_count_the_pr_of_the_last_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gh = FakeGh()
    create(gh, "long-line")
    for pr in [*[7] * 100, 8]:
        gh("issue", "comment", "1", "--body", OCCURRENCE.format(pr))
    finding.main(["list"], gh)
    assert capsys.readouterr().out == f"long-line  2 PRs  {ISSUES}/1\n"
    record(gh, tmp_path)
    assert gh.issue["labels"] == ["finding", "promote"]
