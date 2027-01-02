from pathlib import Path
from subprocess import CompletedProcess

import check
import pytest
from check_test import committed, forked, git


@pytest.mark.timeout(20)
def test_an_open_merge_stops_the_run_before_any_step_and_its_commit_lets_it_go_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    forked(tmp_path, "      - run: uv run pytest\n")
    git(tmp_path, "checkout", "-q", "-b", "main")
    committed(tmp_path, {"b.py": "main\n"})
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(tmp_path, "checkout", "-q", "feature/x")
    committed(tmp_path, {"a.py": "pr\n"})
    git(tmp_path, "merge", "-q", "--no-commit", "origin/main")

    def echoed(_: Path, command: list[str]) -> CompletedProcess[bytes]:
        return CompletedProcess(command, 0, b"")

    monkeypatch.setattr(check, "echoed", echoed)
    stopped = (check.main(tmp_path), capsys.readouterr().out)
    assert stopped == (1, f"{check.MERGING}\n")
    git(tmp_path, "commit", "-q", "--no-edit")
    assert check.main(tmp_path) == 0


@pytest.mark.timeout(20)
def test_a_pr_on_another_branch_passes_with_a_run_since_main_or_its_base_until_a_change(
    tmp_path: Path,
) -> None:
    forked(tmp_path, "      - run: |\n          uv run pytest\n")
    git(tmp_path, "branch", "main")
    committed(tmp_path, {"b.py": "the branch below\n"})
    git(tmp_path, "checkout", "-q", "-b", "above")
    committed(tmp_path, {"a.py": "above\n"})
    for since in ("feature/x", "main"):
        git(tmp_path, "update-ref", "refs/remotes/origin/main", since)
        assert check.main(tmp_path) == 0
        committed(tmp_path, {})
        git(tmp_path, "update-ref", "refs/remotes/origin/main", "main")
        assert check.verify(tmp_path, "feature/x", "HEAD", "above") == 0
    committed(tmp_path, {"a.py": "changed\n"})
    assert check.verify(tmp_path, "feature/x", "HEAD", "above") == 1
