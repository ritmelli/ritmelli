"""A measure on Windows, on a scratch branch that is closed with no merge. The scenario with a
process that dies with the turn stops at its kill there, because the fixture of the priority says the
platform is Linux. Here a copy of its file kills in two ways that Windows has, and goes on."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

FOLDER = Path(__file__).parent / "youtube"
KILL = "    other[0].kill()\n"
WAYS = {
    "os.kill with SIGTERM": (
        "    os.kill(other[0].pid, signal.SIGTERM)\n",
        ("import os\n", "import os\nimport signal\n"),
    ),
    "Child.kill with the real platform": (
        '    with monkeypatch.context() as real:\n        real.setattr(sys, "platform", "win32" if os.name == "nt" else "linux")\n'
        "        other[0].kill()\n",
        ("", ""),
    ),
}


@pytest.mark.skipif(os.environ.get("GITHUB_JOB") != "pytest", reason="only the Windows pytest job measures")
@pytest.mark.timeout(300)
def test_measure(capfd: pytest.CaptureFixture[str]) -> None:
    codes = list[int]()
    text = (FOLDER / "direct_link_test.py").read_text("utf-8")
    assert text.count(KILL) == 1
    copy = FOLDER / "direct_link_copy_test.py"
    with capfd.disabled():
        print(flush=True)
        try:
            for way, (kill, (old, new)) in WAYS.items():
                copy.write_text(text.replace(KILL, kill).replace(old, new, 1), "utf-8")
                for asked in ([], *[["-k", "another_process_holds"]] * 4):
                    command = [sys.executable, "-B", "-m", "pytest", "-q", "--tb=short", "--durations=6", "-p", "no:cacheprovider", str(copy), *asked]
                    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
                    codes.append(done.returncode)
                    print(f"##### {way}, {'the scenario alone' if asked else 'the whole file'}: exit {done.returncode}", flush=True)
                    lines = done.stdout.splitlines()
                    print(*[each[:300] for each in lines if " call " in each or " passed" in each or " failed" in each or each.startswith(("E ", "FAILED"))], sep="\n", flush=True)
        finally:
            copy.unlink(missing_ok=True)
    assert not any(codes)
