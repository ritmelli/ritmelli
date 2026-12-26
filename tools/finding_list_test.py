import json
import subprocess
from pathlib import Path

import finding
import pytest
from finding_test import ISSUES, FakeGh, page, record


def test_no_issue_prints_no_findings_yet(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[tuple[list[str], float]] = []
    empty = json.dumps({"data": {"repository": {"issues": page([])}}})

    def run(
        command: list[str], timeout: float, **_: object
    ) -> subprocess.CompletedProcess[str]:
        asked.append((command[:2], timeout))
        return subprocess.CompletedProcess(command, 0, empty)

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
