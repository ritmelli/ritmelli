from pathlib import Path

import finding
import pytest
from finding_test import ISSUES, FakeGh, record


@pytest.mark.parametrize("reason", ["not_planned", "duplicate"])
def test_an_archived_finding_takes_the_occurrence_stays_closed_and_lists_last(
    reason: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gh = FakeGh()
    record(gh, tmp_path, name="dead-branch")
    gh.issue |= {"state": "closed", "reason": reason}
    record(gh, tmp_path, name="dead-branch", pr="8")
    assert gh.issue["labels"] == ["finding"]
    gh.issue["labels"].append("promote")
    record(gh, tmp_path)
    capsys.readouterr()
    assert finding.main(["list"], gh) == 0
    assert capsys.readouterr().out == (
        f"long-line  1 PR  {ISSUES}/2\ndead-branch  2 PRs  archived  {ISSUES}/1\n"
    )


@pytest.mark.parametrize(
    ("merged", "closer"),
    [(None, None), ("2026-12-14T09:43:43Z", None), ("2026-12-14T09:43:40Z", 9)],
)
def test_a_closed_finding_comes_back_only_for_the_pr_that_closed_it_or_a_later_one(
    merged: str | None, closer: int | None, tmp_path: Path
) -> None:
    gh = FakeGh()
    closed = "2026-12-14T09:43:42Z"
    gh.pulls = {"7": "2026-12-05T18:04:07Z", "8": closed, "9": merged}
    record(gh, tmp_path)
    record(gh, tmp_path)
    gh.issue |= {"state": "closed", "reason": "completed", "closedAt": closed}
    gh.issue["closers"] = [7, closer]
    record(gh, tmp_path)
    record(gh, tmp_path, pr="8")
    assert (gh.issue["state"], gh.issue["labels"]) == ("closed", ["finding"])
    assert len(gh.issue["comments"]) == 3
    record(gh, tmp_path, pr="9")
    labels = ["finding", "rule-missed", "promote"]
    assert (gh.issue["state"], gh.issue["labels"]) == ("open", labels)
