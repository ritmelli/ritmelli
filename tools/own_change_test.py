import hashlib
import io
import runpy
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from subprocess import CompletedProcess
from typing import Any

import pytest
from check_test import committed, git
from own_change import own_change

TOOL = Path(__file__).with_name("own_change.py")
CAUGHT = "elevator/caught/pr.json"
START = {"a.py": "x = 1\n", "b.py": "import a\nimport h\n", "c.py": "clips = 1\n"}
IMPORTS = "import a\nimport c\nimport e\nimport g\nimport h\n"
SORTED = "import a\nimport c\nimport d\nimport e\nimport g\nimport h\n"
LOST = b"lost\n"
MERGES: tuple[tuple[str, dict[str, str]], ...] = (
    ("resolved", {}),
    ("outside", {"c.py": "gone = 1\n"}),
    ("added", {"b.py": SORTED + "new = 2\n"}),
    ("binary", {"e.bin": "\0"}),
    ("unreadable", {"u.py": LOST.decode()}),
)
SHEET = "await sheet;\n\n"
MUTE = "/**\n * The Mute voice key.\n */\nfunction muteVoice() {}\n\n"
LOCK = "/**\n * Locks the open search.\n */\nfunction lockSearch() {}\n\n"
DESK = "/**\n * The desk.\n */\nexport function mount() {}\n"
Tree = dict[str, str | None]
BEFORE: Tree = {
    "desk.css": "a {}\n",
    "desk.js": SHEET + MUTE + DESK,
    "e.py": "",
    "f.py": "def f():\n    pass\ndef g():\n    return 1\n",
    "vu.css": ".vu {}\n",
    "vu.js": "export function vu() {}\n",
    "vu.webp": "\0vu\n",
    "x.py": "x = 1\n",
}
MAIN: Tree = {
    "desk.css": "a { top: 0; }\n",
    "desk.js": SHEET + MUTE + LOCK + DESK,
    "f.py": "def f():\n    y = 2\ndef g():\ndef g():\n    return 1\n",
    "vu.css": ".vu { top: 0; }\n",
    "vu.js": "export function vu() {\n  draw();\n}\n",
    "vu.webp": "\0vu 2\n",
}
OPENED: dict[str, Tree] = {
    "vu": {
        "desk.css": "a { left: 0; }\n",
        "vu.css": None,
        "vu.js": None,
        "vu.webp": None,
    },
    "desk": {"desk.js": SHEET + DESK},
    "f": {"f.py": "def f():\n    x = 1\ndef g():\n    return 1\n"},
}
GONE: Tree = {"desk.css": None, "vu.js": None, "vu.webp": None}
KEPT = SHEET + LOCK + DESK
BOTH = "def f():\n    x = 1\n    y = 2\ndef g():\n    return 1\n"
RESOLVED: dict[str, tuple[str, Tree]] = {
    "deleted-and-kept": ("vu", GONE | {"vu.css": ".vu { top: 1; }\n"}),
    "above": ("desk", {"desk.js": KEPT}),
    "below": ("f", {"f.py": BOTH}),
    "deleted-and-outside": ("vu", GONE | {"x.py": "x = 2\n"}),
    "deleted-and-empty": ("vu", GONE | {"e.py": None}),
    "above-and-outside": ("desk", {"desk.js": KEPT.replace("sheet", "sheets")}),
}


def history(root: Path) -> None:
    git(root, "init", "-q", "-b", "main")
    committed(root, START)
    git(root, "switch", "-qc", "side")
    committed(root, {"f.py": "f\n"})
    git(root, "switch", "-qc", "opened", "main")
    committed(root, {"a.py": "x = 2\n", "b.py": IMPORTS, CAUGHT: "{}\n"})
    git(root, "switch", "-q", "main")
    committed(root, {"d.py": "d\n"})
    git(root, "switch", "-qc", "merged", "opened")
    git(root, "merge", "-q", "--no-edit", "main")
    git(root, "switch", "-qc", "branch")
    git(root, "merge", "-q", "--no-edit", "side")
    git(root, "switch", "-q", "main")
    committed(root, {"a.py": "x = 1 + y\n", "b.py": "import a\nimport d\nimport h\n"})
    for name, files in MERGES:
        git(root, "switch", "-qc", name, "merged")
        git(root, "merge", "-q", "-s", "ours", "--no-commit", "main")
        committed(root, {"a.py": "x = 2 + y\n", "b.py": SORTED} | files)
    git(root, "switch", "-qc", "caught", "resolved")
    committed(root, {CAUGHT: "[]\n"})
    git(root, "switch", "-qc", "changed")
    committed(root, {"a.py": "x = 3 + y\n"})
    blob = hashlib.sha1(b"blob %d\0%b" % (len(LOST), LOST)).hexdigest()
    lost = root / ".git" / "objects" / blob[:2] / blob[2:]
    lost.chmod(0o644)
    lost.unlink()


def put(root: Path, tree: Tree) -> None:
    for path, text in tree.items():
        if text is None:
            (root / path).unlink(missing_ok=True)
    committed(root, {path: text for path, text in tree.items() if text is not None})


@pytest.fixture(scope="module")
def pulled(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("pulled")
    git(root, "init", "-q", "-b", "main")
    put(root, BEFORE)
    for name, tree in OPENED.items():
        git(root, "switch", "-qc", name, "main")
        put(root, tree)
    git(root, "switch", "-q", "main")
    put(root, MAIN)
    for name, (opened, tree) in RESOLVED.items():
        git(root, "switch", "-qc", name, opened)
        git(root, "merge", "-q", "-s", "ours", "--no-commit", "main")
        put(root, MAIN | tree)
    return root


def keeps_the_id(merge: str) -> bool:
    return own_change("main", merge) == own_change("main", RESOLVED[merge][0])


@pytest.mark.timeout(10)
def test_a_merge_of_main_keeps_the_id_through_its_conflicts_and_a_change_outside_them_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    history(tmp_path)
    monkeypatch.chdir(tmp_path)
    same = ("opened", "merged", "resolved", "caught")
    kept = {own_change("main", head) for head in same}
    other = ("outside", "added", "binary", "unreadable", "branch", "changed")
    changed = [own_change("main", head) in kept for head in other]
    assert (len(kept), changed) == (1, [False] * 6)


@pytest.mark.timeout(10)
def test_it_prints_one_id_per_head_and_a_head_the_clone_lacks_or_the_base_holds_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    committed(tmp_path, {"a.py": "a\n"})
    git(tmp_path, "switch", "-qc", "pr")
    committed(tmp_path, {"a.py": "b\n"})
    committed(tmp_path, {"a.py": "c\n"})
    real: Callable[..., Any] = subprocess.run

    def run(*args: Any, timeout: float, **kwargs: Any) -> CompletedProcess[bytes]:
        return real(*args, timeout=timeout, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(TOOL), "main"])
    monkeypatch.setattr(sys, "stdin", io.StringIO("pr\n\npr 1234567 main\n"))
    runpy.run_path(str(TOOL), run_name="__main__")
    printed = capsys.readouterr().out
    first = printed.split("\n")[0]
    assert (printed, len(first)) == (f"{first}\n{first}\n1234567\nmain\n", 40)


@pytest.mark.timeout(10)
def test_a_merge_that_resolves_a_conflict_by_deleting_the_file_or_keeping_and_changing_it_keeps_the_id(
    pulled: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(pulled)
    assert keeps_the_id("deleted-and-kept")


@pytest.mark.timeout(10)
def test_a_line_the_diff_slides_out_of_a_conflict_that_holds_its_copy_keeps_the_id(
    pulled: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(pulled)
    assert (keeps_the_id("above"), keeps_the_id("below")) == (True, True)


@pytest.mark.timeout(10)
def test_a_change_outside_the_conflicts_of_those_merges_still_counts(
    pulled: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(pulled)
    outside = ("deleted-and-outside", "deleted-and-empty", "above-and-outside")
    assert [keeps_the_id(merge) for merge in outside] == [False, False, False]
