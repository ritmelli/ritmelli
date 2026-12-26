from pathlib import Path
from subprocess import CalledProcessError

import finding
import pytest
from finding_test import ISSUES, FakeGh, record

OCCURRENCE = "<!-- occurrence pr={} file=src/a.py line=3 kind=rule -->"


def create(gh: FakeGh, *names: str) -> None:
    new = ("--label", "finding", "--body", OCCURRENCE.format(7))
    for name in names:
        gh("issue", "create", "--title", f"finding: {name}", *new)


def test_a_record_reads_once_and_writes_only_what_is_new_and_allowed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """GitHub gives no role to an installation, such as the token of a workflow: the
    labels come first there, and stop the one that cannot write before its comment."""
    gh = FakeGh()
    gh.permission = "ADMIN"
    record(gh, tmp_path, name="dead-branch")
    gh.permission = "MAINTAIN"
    record(gh, tmp_path)
    gh.issue |= {"state": "closed", "reason": "completed"}
    record(gh, tmp_path)
    labels = ["label create"] * len(finding.LABELS)
    first = ["api graphql", *labels, "issue create"]
    second = ["api graphql", "issue create"]
    back = ["api graphql", "issue reopen", "issue comment", "issue edit"]
    assert gh.calls == [*first, *second, *back]
    capsys.readouterr()
    gh.calls.clear()
    gh.permission = "READ"
    record(gh, tmp_path, "--dry-run", name="long-lines")
    assert capsys.readouterr().out.startswith("would create issue finding: long-lines")
    with pytest.raises(SystemExit, match="cannot write to the repository"):
        record(gh, tmp_path)
    gh.renamed = True
    with pytest.raises(CalledProcessError):
        record(gh, tmp_path)
    assert gh.calls == ["api graphql"] * 3
    gh.renamed = False
    gh.permission = None
    record(gh, tmp_path, "--dry-run")
    shown = capsys.readouterr().out
    assert shown.startswith(f"would ensure labels {', '.join(finding.LABELS)}\n")
    gh.calls.clear()
    assert record(gh, tmp_path) == 0
    gh.refuses_writes = True
    with pytest.raises(CalledProcessError):
        record(gh, tmp_path)
    allowed = ["api graphql", *labels, "issue comment"]
    assert gh.calls == [*allowed, "api graphql", "label create"]


def test_250_findings_list_in_three_calls(capsys: pytest.CaptureFixture[str]) -> None:
    gh = FakeGh()
    names = [f"long-line-{number}" for number in range(100, 350)]
    create(gh, *names, "without-the-label")
    gh.issue["labels"] = []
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
    assert longer["comments"] == []
    assert "pr=8 " in shorter["comments"][0]["body"]


def test_a_list_reads_an_issue_again_only_past_100_comments_and_counts_the_last_one(
    capsys: pytest.CaptureFixture[str],
) -> None:
    gh = FakeGh()
    create(gh, "long-line")
    gh.issue["comments"] = [{"body": OCCURRENCE.format(7)}] * 100
    gh.calls.clear()
    finding.main(["list"], gh)
    gh.issue["comments"].append({"body": OCCURRENCE.format(8)})
    finding.main(["list"], gh)
    assert gh.calls == ["api graphql", "api graphql", "issue view"]
    assert capsys.readouterr().out.endswith(f"\nlong-line  2 PRs  {ISSUES}/1\n")
