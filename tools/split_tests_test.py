import re

import pytest

pytest_plugins = ("pytester",)
INI = "[pytest]\ntestpaths = tests\npython_files = *_test.py\n"
NOTED = """\
import os
import time
from pathlib import Path

NOTES = Path("imported.txt")
with NOTES.open("a") as notes:
    print(Path(__file__).name[:2], file=notes)
"""
PASSES = "def test_it():\n    pass\n"
FAILS = "def test_it():\n    assert False\n"
DIES = "def test_it():\n    os._exit(1)\n"
WAITS = """\
def test_it():
    until = time.monotonic() + 10
    while NOTES.read_text().split().count("67") < 2 and time.monotonic() < until:
        time.sleep(0.01)
    time.sleep(0.5)
"""
FILES = [f"{number:02}" for number in range(68)]


def planted(
    pytester: pytest.Pytester, request: pytest.FixtureRequest, **bodies: str
) -> None:
    root = request.config.rootpath / "conftest.py"
    pytester.makeconftest(root.read_text(encoding="utf-8"))
    pytester.makeini(INI)
    for file in FILES:
        body = NOTED + bodies.get(f"file_{file}", PASSES)
        pytester.makepyfile(**{f"tests/{file}_test": body})


def imported(pytester: pytest.Pytester) -> list[str]:
    return sorted((pytester.path / "imported.txt").read_text("utf-8").split())


def reds(result: pytest.RunResult) -> list[str]:
    lines = (re.match(r"(FAILED|ERROR) tests/(\d+)", line) for line in result.outlines)
    return sorted(f"{line[2]} {line[1]}" for line in lines if line)


@pytest.mark.timeout(60)
def test_each_file_is_imported_by_one_process_and_each_test_runs_once(
    pytester: pytest.Pytester, request: pytest.FixtureRequest
) -> None:
    planted(pytester, request)
    two = ("--dist=load", "--tx=2*popen")
    result = pytester.runpytest_subprocess(*two, "-v", timeout=50)
    ran = re.findall(r"\[gw(\d)\] .* PASSED tests/(\d+)", result.stdout.str())
    dealt = zip(FILES, "0" * 32 + "1" * 32 + "0" * 4, strict=True)
    assert sorted((file, part) for part, file in ran) == [*dealt]
    assert imported(pytester) == FILES
    assert re.findall(r"\[ *(\d+)%\]", result.stdout.str())[-1] == "100"
    assert result.ret == pytest.ExitCode.OK


@pytest.mark.timeout(60)
def test_the_tests_a_dead_process_left_run_in_another(
    pytester: pytest.Pytester, request: pytest.FixtureRequest
) -> None:
    first = {"file_05": FAILS, "file_08": "import missing\n", "file_67": DIES}
    second = {"file_32": WAITS, "file_40": DIES, "file_50": DIES, "file_63": FAILS}
    planted(pytester, request, **first, **second)
    result = pytester.runpytest_subprocess("-n2", timeout=50)
    failed = [f"{file} FAILED" for file in ("05", "40", "50", "63", "67")]
    assert reds(result) == sorted([*failed, "08 ERROR"])
    result.assert_outcomes(passed=62, failed=5, errors=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED


@pytest.mark.timeout(60)
def test_a_process_that_dies_as_it_imports_its_files_fails_the_run(
    pytester: pytest.Pytester, request: pytest.FixtureRequest
) -> None:
    planted(pytester, request, file_01="os._exit(1)\n")
    result = pytester.runpytest_subprocess("-n2", "--max-worker-restart=1", timeout=50)
    assert result.ret == pytest.ExitCode.TESTS_FAILED


@pytest.mark.timeout(60)
@pytest.mark.parametrize("option", ["-x", "--lf", "tests"])
def test_a_run_that_wants_fewer_tests_gives_every_file_to_each_process(
    option: str, pytester: pytest.Pytester, request: pytest.FixtureRequest
) -> None:
    planted(pytester, request)
    result = pytester.runpytest_subprocess("-n2", option, timeout=50)
    result.assert_outcomes(passed=len(FILES))
    assert imported(pytester) == sorted(FILES * 2)
