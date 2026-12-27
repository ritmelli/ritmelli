import subprocess
from pathlib import Path
from subprocess import CompletedProcess
from unittest import mock

import commit_files
import pytest
from check import GIT_TIMEOUT, git
from check_test import SETTINGS, committed, planted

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


def loose(root: Path, named: str) -> Path:
    kept = git(root, "rev-parse", named).strip()
    path = root / ".git/objects" / kept[:2] / kept[2:]
    path.chmod(0o600)
    return path


def committed_by_git(root: Path, mode: str, named: str, path: bytes) -> None:
    row = f"{mode} {git(root, 'rev-parse', named).strip()}\t".encode() + path + b"\0"
    asked = "git -c core.protectNTFS=false update-index -z --index-info".split()
    subprocess.run(
        asked, cwd=root, input=row, capture_output=True, check=True, timeout=GIT_TIMEOUT
    )
    git(root, *SETTINGS, "commit", "-qm", "change")


def test_each_file_of_the_commit_comes_out_with_the_bytes_of_its_object(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "core.attributesFile", str(tmp_path / ".git/of_the_person"))
    committed(tmp_path, FILES | OTHERS)
    committed_by_git(tmp_path, "100755", "HEAD:LICENSE", b"ui/src/a\tb.js")
    committed_by_git(tmp_path, "100644", "HEAD:ui/src/main.js", b"ui/src/caf\xe9.js")
    planted(tmp_path, {".git/info/attributes": HIDDEN, "ui/src/main.js": "changed();"})
    git(tmp_path, "add", "ui")
    git(tmp_path, "replace", "HEAD:ui/src/main.js", "HEAD:LICENSE")
    whole = {path: text.encode() for path, text in FILES.items()}
    whole["ui/src/a\tb.js"] = whole["LICENSE"]
    whole["ui/src/caf\udce9.js"] = whole["ui/src/main.js"]
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path.parent))
    assert commit_files.committed(tmp_path) == whole


def test_with_no_commit_to_read_or_no_git_it_ends_in_one_line_and_gives_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    clone = tmp_path / "clone"
    clone.mkdir()
    refused(capfd, clone, "does not give the list of its files")
    git(tmp_path, "init", "-q")
    committed(tmp_path, {"clone/LICENSE": ""})
    refused(capfd, clone, "does not give the list of its files")
    git(clone, "init", "-q")
    refused(capfd, clone, "does not give the list of its files")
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
    kept = loose(tmp_path, "HEAD:ui/src/main.js")
    for harm in (lambda: kept.write_bytes(kept.read_bytes()[:-1]), kept.unlink):
        harm()
        refused(capfd, tmp_path, "does not have every file of it")
    loose(tmp_path, "HEAD:ui/src").unlink()
    refused(capfd, tmp_path, "does not give the list of its files")
    late = subprocess.TimeoutExpired("git", GIT_TIMEOUT)
    run = mock.Mock(side_effect=[late, CompletedProcess([], 0, b"", b""), late])
    monkeypatch.setattr(subprocess, "run", run)
    for _ in range(2):
        with pytest.raises(subprocess.TimeoutExpired):
            commit_files.committed(tmp_path)
    asked = [(call.args[0][4], call.kwargs["timeout"]) for call in run.mock_calls]
    assert asked == [("ls-tree", GIT_TIMEOUT)] * 2 + [("cat-file", GIT_TIMEOUT)]


def test_a_link_or_a_submodule_is_refused_whether_or_not_git_has_what_it_names(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    git(tmp_path, "init", "-q")
    committed(tmp_path, FILES)
    gone, link = ("160000", "1" * 40), ("120000", "HEAD:LICENSE")
    for mode, named in (gone, ("160000", "HEAD"), link):
        committed_by_git(tmp_path, mode, named, b"ui/vendor")
        refused(capfd, tmp_path, "has a link or a submodule in it, not only files")
