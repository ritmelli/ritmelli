import os
import subprocess
import sys
from pathlib import Path

import pytest
from prove import AT_ONCE
from prove_restart_test import FAKE, PASSED, RESTART
from prove_test import TOOL

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="a fork of Linux")

APP = """
import sys
from ritmelli.transports import mock

def main(argv):
    return mock.main(argv[1:])

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
"""
MOCK = """
import os, sys
from importlib import import_module
import numpy

EFFECT_PACKAGES = ("ritmelli.ports",)
IMPORTED_BY = os.getpid()
THREADS = len(os.listdir("/proc/self/task"))
RAN = []

def discover(package):
    return import_module(f"{package.__name__}.late")

def executors(mode, packages):
    return [import_module(f"{package}.{mode}") for package in packages]

def main(args):
    import ritmelli.features

    late = [discover(ritmelli.features), *executors("mock", EFFECT_PACKAGES)]
    parts = (sys.modules[__name__], *late)
    shared = all(part.IMPORTED_BY == os.getppid() for part in parts)
    print("app", os.getpid(), THREADS, len(RAN), shared, file=sys.stderr, flush=True)
    RAN.append(1)
    sys.argv[1:] = args
    exec(FAKE, {"os": os})
"""
LATE = "import os\n\nIMPORTED_BY = os.getpid()\n"
DIES = "os.kill(os.getpid(), 9)"
REFUSES_THEN_DIES = f"import os, time; os.closerange(3, 99); time.sleep(0.5); {DIES}"
MORE_THAN_AT_ONCE = sorted(map(str, range(AT_ONCE + 1)))
LEAVES = """class Left:
    def __del__(self):
        raise RuntimeError

left = Left()
left.itself = left
del left
sys.exit(1)"""
NO_PORTS = "the app exited before it printed its ports"
LOGGED = "the app logged a traceback"
SHORT = (
    f"import sys; sys.path[0] = {str(TOOL.parent)!r}; import prove;"
    " prove.STOP_TIMEOUT = 0.5; sys.exit(prove.main(sys.argv[1:]))"
)


def proved(
    tmp_path: Path, mock: str, *scripts: str, tool: tuple[str, ...] = (str(TOOL),)
) -> tuple[int, list[str], list[list[str]]]:
    files = {
        "ritmelli/__init__.py": "",
        "ritmelli/app.py": APP,
        "ritmelli/transports/mock.py": mock,
        "ritmelli/features/late.py": LATE,
        "ritmelli/ports/mock.py": LATE,
    } | {f"scripts/mix/{name}.proof.toml": RESTART for name in scripts}
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, "utf-8")
    done = subprocess.run(
        [sys.executable, *tool, "--scripts", str(tmp_path / "scripts")],
        env=os.environ | {"PYTHONPATH": str(tmp_path)},
        capture_output=True,
        encoding="utf-8",
        timeout=8,
    )
    apps = [line.split()[1:] for line in done.stderr.splitlines() if line[:4] == "app "]
    return done.returncode, sorted(done.stdout.splitlines()), apps


def faking(fake: str) -> str:
    return f"{MOCK}\n\nFAKE = {fake!r}\n"


@pytest.mark.timeout(10)
def test_each_script_and_restart_is_a_fresh_fork_of_one_thread_that_did_every_import(
    tmp_path: Path,
) -> None:
    code, lines, apps = proved(tmp_path, faking(FAKE), "a", "b", "c")
    passed = [f"PASS {name}.proof.toml step {n}" for name in "abc" for n in (1, 2, 3)]
    assert (code, lines) == (0, passed)
    assert [app[1:] for app in apps].count(["1", "0", "True"]) == len(apps) - 1 == 6


@pytest.mark.timeout(10)
@pytest.mark.parametrize(("ending", "code", "left"), [(DIES, -9, 0), (LEAVES, 1, 1)])
def test_an_app_that_dies_or_leaves_an_error_fails_as_an_app_opened_alone(
    ending: str, code: int, left: int, tmp_path: Path
) -> None:
    fake = faking(FAKE.replace("sys.exit(0)", ending))
    exited, lines, _ = proved(tmp_path, fake, "play")
    assert (exited, [each for each in lines if each.startswith("FAIL")]) == (
        1,
        [
            f"FAIL every command: the app exited with {code}",
            *[f"FAIL every command: {LOGGED}"] * left,
            f"FAIL play.proof.toml step 2: the app exited with {code}",
            *[f"FAIL play.proof.toml: {LOGGED}"] * 2 * left,
        ],
    )


@pytest.mark.timeout(10)
@pytest.mark.parametrize(
    ("mock", "told"),
    [("raise RuntimeError", [NO_PORTS, LOGGED]), (REFUSES_THEN_DIES, [NO_PORTS])],
)
def test_an_import_that_raises_or_dies_gives_every_script_the_lines_of_an_app_alone(
    mock: str, told: list[str], tmp_path: Path
) -> None:
    code, lines, _ = proved(tmp_path, mock, *MORE_THAN_AT_ONCE)
    names = [*(f"{n}.proof.toml" for n in MORE_THAN_AT_ONCE), "every command"]
    assert (code, lines) == (1, [f"FAIL {n}: {line}" for n in names for line in told])


@pytest.mark.timeout(10)
def test_an_app_that_does_not_end_in_time_is_killed_and_no_process_stays(
    tmp_path: Path,
) -> None:
    fake = FAKE.replace("read()\n", "read()\nthreading.Event().wait(30)\n")
    _, lines, apps = proved(tmp_path, faking(fake), "play", tool=("-c", SHORT))
    assert lines == [
        "FAIL every command: the app did not exit in 0.5 s",
        "FAIL play.proof.toml step 2: the app did not exit in 0.5 s",
        'FAIL play.proof.toml step 3: fake.sent [] does not match ["play"]',
        f"{PASSED} 1",
    ]
    assert len(apps) == 3
    assert not [pid for pid, *_ in apps if Path(f"/proc/{pid}").exists()]
