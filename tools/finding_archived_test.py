from pathlib import Path

import finding
import pytest
from finding_test import ISSUES, FakeGh, record


@pytest.mark.parametrize("reason", ["not_planned", "duplicate", None])
def test_an_archived_finding_takes_the_occurrence_stays_closed_and_lists_last(
    reason: str | None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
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
