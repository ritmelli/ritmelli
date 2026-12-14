import io
import json
import re
import runpy
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from subprocess import CompletedProcess
from typing import Any

import check
import pytest

TOOL = Path(__file__).with_name("check.py")
SETTINGS = (
    "-c user.name=check -c user.email= -c commit.gpgsign=false -c maintenance.auto=false"
).split()
TIME = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00"
STEPS = """    steps:
      - run: uv sync --locked
      - run: uv run ruff check --ignore-noqa
      - run: uv run ruff format --check
      - run: uv run pyright
      # run: uv run mypy
      - run: uv run lint-imports
      - run: echo uv
      - run: uv run python tools/check_layout.py
      - name: Our rules
        run: uv run python tools/lint/run.py
      - run: uv run pytest
      - name: actionlint
        run: |
          uv run actionlint
"""
OUTPUTS = {
    "uv sync --locked": "error: the lockfile needs to be updated\n",
    "uv run ruff check --ignore-noqa": "F401 [*] `os` imported but unused\n",
    "uv run ruff format --check": " --> src\\e.py:7:14\n --> src\\f.py:2:1 is cached\n",
    "uv run pyright": "2 errors, 1 warning\n",
    "uv run lint-imports": "Contracts\r\nSubprocess BROKEN\r\nNo BROKEN port KEPT\r\n",
    "uv run python tools/check_layout.py": "src/f.py: 301 lines.\nSyntaxError: x\n",
    "uv run python tools/lint/run.py": "src/g.py:5: no-comments: a.\n",
    "uv run pytest": "FAILED tools/h_test.py::test_h - assert\npkg\\slow_test.py .+ Timeout +\n+ Timeout +\n",
}
NOTED = [
    ("uv sync --locked", "uv sync --locked", ""),
    ("ruff check", "F401", "src/a.py"),
    ("ruff format", "uv run ruff format --check", "src/e.py"),
    ("pyright", "reportAssignmentType", "src/b.py"),
    ("pyright", "uv run pyright", "src/c.py"),
    ("pyright", "reportDeprecated", "src/d.py"),
    ("lint-imports", "Subprocess", ""),
    ("python tools/check_layout.py", "uv run python tools/check_layout.py", "src/f.py"),
    ("python tools/lint/run.py", "no-comments", "src/g.py"),
    ("pytest", "uv run pytest", "tools/h_test.py"),
    ("pytest", "uv run pytest", "pkg/slow_test.py"),
]
RECORD = [
    ("feature/x", "ruff check", "F401", "src/a.py", "t1"),
    ("main", "ruff check", "F401", "src/a.py", "t2"),
    ("feature/x", "ruff check", "F401", "src/a.py", "t3"),
    ("feature/x", "pytest", "uv run pytest", "tools/h_test.py", "t4"),
]
HELD = [
    ("pyright", "reportUnknownVariableType", "src/z.py", "t0"),
    ("ruff check", "F401", "src/a.py", "t5"),
]
WRITTEN = """{
  "caught": [
    {"file": "src/z.py", "rule": "reportUnknownVariableType", "time": "t0", "tool": "pyright"},
    {"file": "src/a.py", "rule": "F401", "time": "t1", "tool": "ruff check"},
    {"file": "tools/h_test.py", "rule": "uv run pytest", "time": "t4", "tool": "pytest"}
  ],
  "fingerprint": "DIGEST"
}
"""


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *SETTINGS, *args], cwd=root, capture_output=True, check=True)


def planted(root: Path, files: dict[str, str]) -> None:
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(text.encode())


def committed(root: Path, files: dict[str, str]) -> None:
    planted(root, files)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "change")


def forked(root: Path, workflow: str) -> None:
    git(root, "init", "-q", "-b", "feature/x")
    files = {".github/workflows/check.yml": workflow, "tools/check.py": ""}
    committed(root, files | {"a.py": "a\n", "b.py": "b\n"})
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")


def red(root: Path) -> Callable[..., CompletedProcess[bytes]]:
    ruff = [{"code": "F401", "filename": str(root / "src" / "a.py")}]
    error, warning = {"severity": "error"}, {"severity": "warning"}
    pyright = [
        {"rule": "reportAssignmentType", "file": str(root / "src/b.py")} | error,
        {"file": str(root / "src/c.py")} | error,
        {"rule": "reportDeprecated", "file": str(root / "src/d.py")} | warning,
        {"file": str(root / "src/i.py"), "severity": "information"},
    ]
    reruns = {
        "uv run ruff check --ignore-noqa --output-format json": json.dumps(ruff),
        "uv run pyright --outputjson": json.dumps({"generalDiagnostics": pyright}),
    }
    texts = OUTPUTS | reruns

    def ran(
        _: Path, command: list[str], stderr: int = subprocess.STDOUT
    ) -> CompletedProcess[bytes]:
        shown = " ".join(command)
        assert stderr == (subprocess.DEVNULL if shown in reruns else subprocess.STDOUT)
        return CompletedProcess(command, 1, texts[shown].encode())

    return ran


@pytest.mark.timeout(5)
def test_a_red_run_notes_what_each_tool_caught_and_writes_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    git(tmp_path, "init", "-q", "-b", "feature/x")
    planted(tmp_path, {".github/workflows/check.yml": STEPS})
    ran = red(tmp_path)
    monkeypatch.setattr(check, "ran", ran)
    monkeypatch.setattr(check, "echoed", ran)
    shown = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(shown, "utf-8", newline="\n"))
    assert check.main(tmp_path) == 1
    sys.stdout.flush()
    printed = "".join(f"$ {step}\n" for step in OUTPUTS)
    assert shown.getvalue().decode() == f"{printed}{check.LEFT}\n"
    lines = (tmp_path / ".git" / check.RECORD).read_text("utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    stamps = {(r.pop("branch"), bool(re.fullmatch(TIME, r.pop("time")))) for r in rows}
    assert stamps == {("feature/x", True)}
    assert [(r["tool"], r["rule"], r["file"]) for r in rows] == NOTED


@pytest.mark.skipif(sys.platform != "win32", reason="msvcrt is only on Windows")
def test_a_note_takes_the_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check.msvcrt, "LK_LOCK", check.msvcrt.LK_NBLCK)
    with (tmp_path / check.RECORD).open("ab") as held:
        held.seek(1 << 40)
        check.msvcrt.locking(held.fileno(), check.msvcrt.LK_NBLCK, 1)
        with pytest.raises(PermissionError):
            check.noted(tmp_path, "feature/x", NOTED)


@pytest.mark.timeout(20)
def test_a_green_run_writes_each_catch_of_the_branch_once_and_verify_passes_on_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    forked(tmp_path, "      - run: |\n          uv run pytest\n")
    (tmp_path / "b.py").unlink()
    keys = ("branch", "tool", "rule", "file", "time")
    rows = [json.dumps(dict(zip(keys, row, strict=True))) + "\n" for row in RECORD]
    held = [dict(zip(keys[1:], row, strict=True)) for row in HELD]
    noted = {f".git/{check.RECORD}": "".join(rows)}
    noted[check.kept("feature/x")] = json.dumps({"caught": held})
    planted(tmp_path, noted | {"a.py": "changed\n", "c.py": "new\n"})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(TOOL)])
    with pytest.raises(SystemExit) as done:
        runpy.run_path(str(TOOL), run_name="__main__")
    assert (done.value.code, capfd.readouterr().out) == (0, f"{check.LEFT}\n")
    written = (tmp_path / "elevator/caught/feature-x.json").read_text("utf-8")
    assert written == WRITTEN.replace("DIGEST", json.loads(written)["fingerprint"])
    committed(tmp_path, {})
    assert check.verify(tmp_path, "origin/main", "HEAD", "feature/x") == 0


@pytest.mark.timeout(5)
def test_a_detached_head_stops_the_run_with_a_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forked(tmp_path, "      - run: |\n          uv run pytest\n")
    git(tmp_path, "checkout", "-q", "--detach")
    shown = (check.main(tmp_path), capsys.readouterr().out)
    assert shown == (1, f"{check.DETACHED}\n")


@pytest.mark.timeout(25)
def test_verify_fails_after_a_change_to_a_file_of_the_pr_and_without_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    forked(tmp_path, "      - run: |\n          uv run pytest\n")
    planted(tmp_path, {"elevator/caught/main.json": "{}\n"})
    assert check.main(tmp_path) == 0
    committed(tmp_path, {"a.py": "changed\n"})
    limits: set[float] = set()
    real: Callable[..., Any] = subprocess.run

    def run(*args: Any, timeout: float, **kwargs: Any) -> CompletedProcess[bytes]:
        limits.add(timeout)
        return real(*args, timeout=timeout, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    base = "origin/main"
    verdicts = [check.verify(tmp_path, base, "HEAD", b) for b in ("feature/x", "x")]
    missing = check.MISSING.format("elevator/caught/x.json")
    printed = f"{check.LEFT}\n{check.STALE}\n{missing}\n"
    said = (verdicts, capsys.readouterr().out, limits)
    assert said == ([1, 1], printed, {60.0})


@pytest.mark.timeout(10)
def test_verify_passes_a_merge_base_without_check_py_and_stops_on_an_unknown_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    git(tmp_path, "init", "-q", "-b", "feature/x")
    committed(tmp_path, {"a.py": "a\n"})
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    committed(tmp_path, {"tools/check.py": ""})
    monkeypatch.chdir(tmp_path)
    argv = [str(TOOL), "--verify", "origin/main", "HEAD", "feature/x"]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as done:
        runpy.run_path(str(TOOL), run_name="__main__")
    assert (done.value.code, capfd.readouterr().out) == (0, f"{check.BEFORE}\n")
    with pytest.raises(subprocess.CalledProcessError):
        check.verify(tmp_path, "no-such-base", "HEAD", "feature/x")
