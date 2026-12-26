import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from ritmelli.transports import run

BASE = "26bfbb0e7a3be21d71a8890d502a6c168522c1b8"
HOLD = """
import sys, time
with open(sys.argv[1]):
    print("held", flush=True)
    time.sleep(10)
"""


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], check=True, capture_output=True, encoding="utf-8"
    ).stdout


def of_the_base() -> ModuleType:
    git("fetch", "-q", "--depth=1", "https://github.com/ritmelli/ritmelli", BASE)
    module = ModuleType("run_of_the_base")
    source = git("show", f"{BASE}:src/ritmelli/transports/run.py")
    sys.modules[module.__name__] = module
    exec(compile(source, "run_of_the_base.py", "exec"), module.__dict__)
    return module


def held(
    remote_token: Callable[[Path], str], data: Path
) -> tuple[str | OSError, float, bool]:
    data.mkdir()
    path = data / "remote-token"
    path.write_bytes(b"old")
    with subprocess.Popen(
        [sys.executable, "-c", HOLD, str(path)], stdout=subprocess.PIPE, text=True
    ) as holder:
        assert holder.stdout and holder.stdout.readline() == "held\n"
        began = time.perf_counter()
        try:
            did: str | OSError = remote_token(data)
        except OSError as error:
            did = error
        took = time.perf_counter() - began
        still = holder.poll() is None
        holder.kill()
    return did, took, still


@pytest.mark.skipif(sys.platform != "win32", reason="os.replace over an open file")
@pytest.mark.timeout(90)
def test_a_program_holds_the_token_file_for_10_s(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = of_the_base()
    for name, remote_token in (("head", run.remote_token), ("base", base.remote_token)):
        data = tmp_path / name
        did, took, still = held(remote_token, data)
        err = capsys.readouterr().err
        left = (data / "remote-token").read_bytes()
        with capsys.disabled():
            print(f"\n[{name}] after {took:.2f} s, file still held: {still}")
            if isinstance(did, OSError):
                print(f"[{name}] raised {did!r}")
            else:
                print(f"[{name}] returned a token of {len(did)} characters")
                print(f"[{name}] the token is in stderr: {did in err}")
            print(f"[{name}] stderr: {err!r}")
            print(f"[{name}] remote-token: {left!r}, files: {[p.name for p in data.iterdir()]}")
        assert still
        assert left == b"old"
        assert isinstance(did, PermissionError) == (name == "base")
