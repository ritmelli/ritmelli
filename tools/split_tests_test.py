import re

import pytest

pytest_plugins = ("pytester",)
INI = "[pytest]\ntestpaths = tests\npython_files = *_test.py\n"
START = """\
import os
import time
from pathlib import Path

import pytest

NOTES = Path("notes.txt")
PROCESS = os.environ.get("PYTEST_XDIST_WORKER")


def note(line):
    with NOTES.open("a") as notes:
        print(PROCESS, line, file=notes)


def wait_for(line):
    until = time.monotonic() + 30
    while line not in NOTES.read_text():
        assert time.monotonic() < until, line
        time.sleep(0.01)


"""
IMPORTED = START + "note(Path(__file__).name[0])\n"
CONFTEST = """\
@pytest.hookimpl(trylast=True)
def pytest_collection_finish():
    note("collected")
"""
PASSES = "def test_it():\n    pass\n"
FAILS = "def test_it():\n    assert False\n"
DIES = "def test_it():\n    os._exit(1)\n"
FILES = "abcdefghi"
PARTS = "001100110"


def planted(
    pytester: pytest.Pytester, request: pytest.FixtureRequest, **bodies: str
) -> None:
    root = (request.config.rootpath / "conftest.py").read_text(encoding="utf-8")
    pytester.makeconftest(re.sub(r"(?m)^NEIGHBORS = \d+$", "NEIGHBORS = 2", root))
    pytester.makeini(INI)
    conftest = START + CONFTEST + bodies.get("conftest", "")
    pytester.makepyfile(**{"tests/conftest": conftest})
    for file in FILES:
        body = IMPORTED + bodies.get(file, PASSES)
        pytester.makepyfile(**{f"tests/{file}_test": body})


def imported(pytester: pytest.Pytester) -> list[str]:
    notes = (pytester.path / "notes.txt").read_text("utf-8").splitlines()
    return sorted(line for line in notes if not line.endswith("collected"))


def reds(result: pytest.RunResult) -> list[str]:
    lines = (re.match(r"(FAILED|ERROR) tests/(\w+)_test", x) for x in result.outlines)
    return sorted(f"{line[2]} {line[1]}" for line in lines if line)


@pytest.mark.timeout(60)
def test_each_file_is_imported_by_one_process_and_each_test_runs_once(
    pytester: pytest.Pytester, request: pytest.FixtureRequest
) -> None:
    planted(pytester, request)
    options = ("-n2", "-v", "-p", "no:cacheprovider")
    result = pytester.runpytest_subprocess(*options, timeout=50)
    ran = re.findall(r"\[(gw\d)\] .* PASSED tests/(\w)_test", result.stdout.str())
    dealt = sorted(f"gw{part} {file}" for part, file in zip(PARTS, FILES, strict=True))
    assert sorted(map(" ".join, ran)) == imported(pytester) == dealt
    assert re.findall(r"\[ *(\d+)%\]", result.stdout.str())[-1] == "100"
    assert result.ret == pytest.ExitCode.OK


@pytest.mark.timeout(60)
def test_the_tests_left_by_dead_processes_of_two_parts_run_in_others(
    pytester: pytest.Pytester, request: pytest.FixtureRequest
) -> None:
    dies_next = 'def test_it():\n    wait_for("gw2 c")\n    os._exit(1)\n'
    first = {"a": dies_next, "b": "import missing\n", "f": FAILS, "i": DIES}
    slow = 'if PROCESS == "gw2":\n    wait_for("gw3 collected")\n'
    second = {"c": slow + DIES, "g": DIES, "h": FAILS}
    planted(pytester, request, **first, **second)
    result = pytester.runpytest_subprocess("-n2", timeout=50)
    failed = [f"{file} FAILED" for file in "acfghi"]
    assert reds(result) == sorted([*failed, "b ERROR"])
    result.assert_outcomes(passed=2, failed=6, errors=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED


@pytest.mark.timeout(60)
def test_the_tests_a_dead_process_left_run_when_the_next_one_finds_other_files(
    pytester: pytest.Pytester, request: pytest.FixtureRequest
) -> None:
    adds = 'def test_it():\n    Path("tests/aa_test.py").touch()\n    os._exit(1)\n'
    planted(pytester, request, c=adds)
    result = pytester.runpytest_subprocess("-n2", timeout=50)
    assert reds(result) == ["aa ERROR", "c FAILED", "d ERROR", "h ERROR"]
    result.assert_outcomes(passed=6, failed=1, errors=3)


@pytest.mark.timeout(60)
def test_processes_that_die_before_the_tests_start_fail_the_run(
    pytester: pytest.Pytester, request: pytest.FixtureRequest
) -> None:
    on_import = 'if PROCESS == "gw0":\n    os._exit(1)\n'
    collected = '    if PROCESS == "gw2":\n        os._exit(1)\n'
    slow = 'wait_for("gw3 collected")\n'
    bodies = {"a": on_import + PASSES, "c": slow + PASSES, "conftest": collected}
    planted(pytester, request, **bodies)
    result = pytester.runpytest_subprocess("-n2", timeout=50)
    result.assert_outcomes(passed=len(FILES))
    assert result.ret == pytest.ExitCode.TESTS_FAILED


@pytest.mark.timeout(60)
def test_each_file_that_some_processes_do_not_find_is_one_error(
    pytester: pytest.Pytester, request: pytest.FixtureRequest
) -> None:
    two = 'if PROCESS in ("gw1", "gw2"):\n    '
    for missed in ("a", FILES):
        ignores = f'collect_ignore_glob = ["[{missed}]_test.py"]\n'
        planted(pytester, request, conftest=two + ignores)
        result = pytester.runpytest_subprocess("-n4", timeout=50)
        assert reds(result) == [f"{file} ERROR" for file in missed]
        assert result.ret == pytest.ExitCode.TESTS_FAILED


@pytest.mark.timeout(60)
def test_any_other_run_gives_every_file_to_each_process(
    pytester: pytest.Pytester, request: pytest.FixtureRequest
) -> None:
    planted(pytester, request)
    each = sorted(f"gw{process} {file}" for process in "01" for file in FILES)
    steps = ("-n2 --sw", "-n2 --sw-skip", "-n2 --sw-reset")
    others = ("-d --tx=2*popen", "-n2 --dist=loadfile")
    for options in ("-n2 -x", "-n2 --lf", "-n2 tests", *steps, *others):
        (pytester.path / "notes.txt").unlink(missing_ok=True)
        result = pytester.runpytest_subprocess(*options.split(), timeout=50)
        result.assert_outcomes(passed=len(FILES))
        assert imported(pytester) == each
