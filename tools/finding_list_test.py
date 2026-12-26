import subprocess
from pathlib import Path

import finding
import pytest
from finding_calls_test import OCCURRENCE, create
from finding_test import ISSUES, FakeGh, record


def test_no_issue_prints_no_findings_yet(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[tuple[list[str], float]] = []

    def run(
        command: list[str], timeout: float, **_: object
    ) -> subprocess.CompletedProcess[str]:
        asked.append((command[:2], timeout))
        return subprocess.CompletedProcess(command, 0, FakeGh()(*command[1:]))

    monkeypatch.setattr(subprocess, "run", run)
    assert finding.main(["list"]) == 0
    said = (capsys.readouterr().out, asked)
    assert said == ("no findings yet\n", [(["gh", "api"], 60.0)])


def test_two_findings_print_their_prs_with_promote_first(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gh = FakeGh()
    record(gh, tmp_path, name="dead-branch")
    for pr in ("7", "8", "8"):
        record(gh, tmp_path, pr=pr)
    capsys.readouterr()
    assert finding.main(["list"], gh) == 0
    assert capsys.readouterr().out == (
        f"long-line  2 PRs  promote  {ISSUES}/2\ndead-branch  1 PR  {ISSUES}/1\n"
    )


@pytest.mark.parametrize(
    ("issues", "label", "calls", "prs"),
    [
        (1, "promote", ["issue comment"], 2),
        (1, "no-lint", ["issue view", "issue comment", "issue edit"], 2),
        (
            2,
            "promote",
            [*["issue view"] * 2, *["issue comment"] * 3, "issue close", "issue edit"],
            3,
        ),
    ],
)
def test_a_record_reads_past_100_comments_only_for_the_label_or_a_twin(
    issues: int,
    label: str,
    calls: list[str],
    prs: int,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Comment 101 of each issue is the only one of its PR."""
    gh = FakeGh()
    create(gh, *["long-line"] * issues)
    for last, issue in enumerate(gh.issues, 8):
        issue["labels"].append(label)
        issue["comments"] = [
            {"body": OCCURRENCE.format(pr)} for pr in [*[7] * 100, last]
        ]
    gh.calls.clear()
    record(gh, tmp_path)
    assert gh.calls == ["api graphql", *calls]
    capsys.readouterr()
    finding.main(["list"], gh)
    shown = f"long-line  {prs} PRs  promote  {ISSUES}/1\n"
    assert capsys.readouterr().out == shown
