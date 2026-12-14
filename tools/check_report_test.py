import json
import subprocess
from pathlib import Path
from subprocess import CompletedProcess

import check
import pytest
from check_test import forked, planted

TIMED_OUT = (
    b"FAILED src/ritmelli/audio/transition/fade_plan_test.py::"
    b"test_the_longest_dj_entry_at_0_95_and_its_return_fit_the_splice"
    b" - Failed: Timeout (>2.0s) from pytest-timeout.\n"
)
FAILED = b"FAILED tools/h_test.py::test_h - assert\n"


@pytest.mark.timeout(5)
def test_a_tool_that_stops_without_a_report_is_noted_as_its_step_and_the_run_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps = "- run: uv run ruff check --ignore-noqa\n- run: uv run pyright\n"
    forked(tmp_path, steps)

    def ran(
        _: Path, command: list[str], stderr: int = subprocess.STDOUT
    ) -> CompletedProcess[bytes]:
        return CompletedProcess(command, 2, b"")

    monkeypatch.setattr(check, "ran", ran)
    monkeypatch.setattr(check, "echoed", ran)
    assert check.main(tmp_path) == 1
    lines = (tmp_path / ".git" / check.RECORD).read_text("utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    assert [(r["tool"], r["rule"], r["file"]) for r in rows] == [
        ("ruff check", "uv run ruff check --ignore-noqa", ""),
        ("pyright", "uv run pyright", ""),
    ]


@pytest.mark.timeout(20)
def test_a_catch_leaves_the_file_only_when_the_same_files_pass_after_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    forked(tmp_path, "- run: uv run pytest\n")
    runs = iter(
        [
            ("a\n", 1, TIMED_OUT),
            ("a\n", 0, b""),
            ("a\n", 1, FAILED),
            ("saved while the step ran\n", 0, b""),
            ("saved while the step ran\n", 0, b""),
        ]
    )

    def echoed(root: Path, command: list[str]) -> CompletedProcess[bytes]:
        text, code, output = next(runs)
        planted(root, {"a.py": text})
        return CompletedProcess(command, code, output)

    monkeypatch.setattr(check, "echoed", echoed)
    for _ in range(5):
        check.main(tmp_path)
    held = json.loads((tmp_path / check.kept("feature/x")).read_text("utf-8"))
    rows = [{k: v for k, v in row.items() if k != "time"} for row in held["caught"]]
    assert rows == [
        {"file": "tools/h_test.py", "rule": "uv run pytest", "tool": "pytest"}
    ]
