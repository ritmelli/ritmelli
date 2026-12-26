import subprocess
from pathlib import Path

import commit_files
import pytest
from check import git
from check_test import committed, planted

pytestmark = pytest.mark.timeout(10)
FILES = {
    "LICENSE": "the license\n",
    "src/ritmelli/features/queue/messages.toml": '["queue.empty"]\r\n',
    "ui/src/main.js": "start();",
}
OTHERS = {
    ".gitattributes": "* -text\n",
    ".git/of_the_person": "*.js export-ignore\n",
}
HIDDEN = "main.js export-ignore\nmessages.toml export-ignore\nLICENSE text eol=crlf\n"


def refused(capfd: pytest.CaptureFixture[str], root: Path, why: str) -> None:
    with pytest.raises(SystemExit, match=f"^no page written: .+ git {why}$"):
        commit_files.committed(root)
    assert capfd.readouterr() == ("", "")


def test_each_file_of_the_commit_comes_out_with_the_bytes_of_its_object(
    tmp_path: Path,
) -> None:
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "core.attributesFile", str(tmp_path / ".git/of_the_person"))
    committed(tmp_path, FILES | OTHERS)
    planted(tmp_path, {".git/info/attributes": HIDDEN, "ui/src/main.js": "changed();"})
    git(tmp_path, "add", "ui")
    git(tmp_path, "replace", "HEAD:ui/src/main.js", "HEAD:LICENSE")
    whole = {path: text.encode() for path, text in FILES.items()}
    assert commit_files.committed(tmp_path) == whole


def test_with_no_commit_to_read_or_no_git_it_ends_in_one_line_and_gives_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    clone = tmp_path / "clone"
    clone.mkdir()
    refused(capfd, clone, "gives none")
    git(tmp_path, "init", "-q")
    committed(tmp_path, {"clone/LICENSE": ""})
    refused(capfd, clone, "gives none")
    git(clone, "init", "-q")
    refused(capfd, clone, "gives none")
    monkeypatch.setenv("PATH", "")
    refused(capfd, clone, "is not on this PC")


def test_a_commit_that_git_cannot_give_whole_or_in_time_is_an_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    git(tmp_path, "init", "-q")
    committed(tmp_path, FILES)
    git(tmp_path, "config", "uploadpack.allowFilter", "true")
    git(tmp_path, "clone", "-qn", "--filter=blob:none", tmp_path.as_uri(), "part")
    refused(capfd, tmp_path / "part", "does not have every file of it")
    last = git(tmp_path, "rev-parse", "HEAD:ui/src/main.js").strip()
    kept = tmp_path / ".git/objects" / last[:2] / last[2:]
    kept.chmod(0o600)
    for harm in (lambda: kept.write_bytes(kept.read_bytes()[:-1]), kept.unlink):
        harm()
        refused(capfd, tmp_path, "does not have every file of it")
    monkeypatch.setattr(commit_files, "GIT_TIMEOUT", 0.0)
    with pytest.raises(subprocess.TimeoutExpired, match="ls-tree"):
        commit_files.committed(tmp_path)
