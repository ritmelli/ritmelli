import json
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


def failed(*names: str) -> bytes:
    return b"".join(
        f"FAILED tools/{n}_test.py::test_{n} - assert\n".encode() for n in names
    )


@pytest.mark.timeout(5)
def test_a_tool_that_stops_without_a_report_is_noted_as_its_step_and_the_run_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps = "- run: uv run ruff check --ignore-noqa\n- run: uv run pyright\n"
    forked(tmp_path, steps)

    def ran(_: Path, command: list[str]) -> CompletedProcess[bytes]:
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
    runs = [
        ("a\n", "a\n", 1, TIMED_OUT),
        ("debug print\n", "debug print\n", 0, b""),
        ("a\n", "a\n", 0, b""),
        ("a\n", "a\n", 1, failed("h")),
        ("fixed\n", "broken\n", 1, failed("i")),
        ("fixed\n", "fixed\n", 0, b""),
        ("fixed\n", "fixed\n", 1, failed("j", "k")),
        ("other\n", "other\n", 0, b""),
    ]
    steps = iter(runs)

    def echoed(root: Path, command: list[str]) -> CompletedProcess[bytes]:
        _, during, code, output = next(steps)
        planted(root, {"a.py": during})
        return CompletedProcess(command, code, output)

    monkeypatch.setattr(check, "echoed", echoed)
    for start, *_ in runs:
        planted(tmp_path, {"a.py": start})
        check.main(tmp_path)
    held = json.loads((tmp_path / check.kept("feature/x")).read_text("utf-8"))
    rows = [{k: v for k, v in row.items() if k != "time"} for row in held["caught"]]
    tests = [f"tools/{n}_test.py" for n in "hijk"]
    assert rows == [
        {"file": f, "rule": "uv run pytest", "tool": "pytest"} for f in tests
    ]


@pytest.mark.timeout(5)
def test_a_file_saved_while_a_step_runs_fails_a_green_run_that_then_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    forked(tmp_path, "- run: uv run pytest\n")
    saved = [f"{n}.py" for n in "abcdef"]

    def echoed(root: Path, command: list[str]) -> CompletedProcess[bytes]:
        planted(root, dict.fromkeys(saved, "saved while the step ran\n"))
        return CompletedProcess(command, 0, b"")

    monkeypatch.setattr(check, "echoed", echoed)
    ended = (check.main(tmp_path), capsys.readouterr().out)
    told = check.CHANGED.format(", ".join(saved))
    assert ended == (1, f"$ uv run pytest\n{check.LEFT}\n{told}\n")
    written = (tmp_path / ".git" / check.RECORD, tmp_path / check.kept("feature/x"))
    assert [path.exists() for path in written] == [False, False]
