import pytest

pytest_plugins = ("pytester",)
OPENS = """\
import subprocess
import sys

import pytest


def test_untimed():
    subprocess.run([sys.executable, "-c", ""], check=True)


@pytest.mark.timeout(5)
def test_timed():
    subprocess.run([sys.executable, "-c", ""], check=True)
"""
LEAVES = """\
import asyncio


async def fails():
    raise OSError("lost")


async def task(read):
    given = asyncio.create_task(fails())
    await asyncio.wait([given])
    if read:
        given.exception()


async def future():
    asyncio.get_running_loop().create_future().set_exception(OSError("gone"))


def test_read():
    asyncio.run(task(True))


def test_task():
    asyncio.run(task(False))


def test_future():
    asyncio.run(future())
"""


@pytest.fixture(autouse=True)
def root_conftest(pytester: pytest.Pytester, request: pytest.FixtureRequest) -> None:
    root = request.config.rootpath / "conftest.py"
    pytester.makeconftest(root.read_text(encoding="utf-8"))


@pytest.mark.timeout(5)
def test_a_test_opens_a_process_only_when_it_says_how_long_it_needs(
    pytester: pytest.Pytester,
) -> None:
    pytester.makepyfile(OPENS)
    result = pytester.runpytest_inprocess("-v")
    result.assert_outcomes(passed=1, failed=1, errors=1)
    result.stdout.fnmatch_lines(
        [
            "*::test_untimed FAILED*",
            "*Failed: subprocess.Popen opens a process*@pytest.mark.timeout(N)*",
        ]
    )


def test_a_test_that_leaves_an_error_nobody_reads_fails(
    pytester: pytest.Pytester, caplog: pytest.LogCaptureFixture
) -> None:
    """The errors of the planted tests reach the log of this one too."""
    pytester.makepyfile(LEAVES)
    result = pytester.runpytest_inprocess()
    caplog.clear()
    result.assert_outcomes(passed=3, errors=2)
    result.stdout.fnmatch_lines(
        [
            "*Failed: Task exception was never retrieved",
            "*OSError('lost')*",
            "*Failed: Future exception was never retrieved",
            "*OSError('gone')*",
        ]
    )


def test_a_failure_in_the_ci_leaves_out_most_of_a_long_difference(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CI", "true")
    pytester.makepyfile("def test_it():\n    assert [0] * 100 == [1] * 100\n")
    result = pytester.runpytest_inprocess()
    result.assert_outcomes(failed=1)
    assert len(result.outlines) < 100
