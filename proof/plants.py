"""Item 2: the tests of the task pass on the head and fail with each plant, one at a time."""

import re
import subprocess
import sys
from pathlib import Path

FILE = Path("src/ritmelli/machine/tasks.py")
TESTS = "src/ritmelli/machine/tasks_run_test.py"
MAIN = sys.argv[1]
HEAD = FILE.read_bytes().decode()


def swap(old, new, times=1):
    assert HEAD.count(old) == times, (old, HEAD.count(old))
    return HEAD.replace(old, new)


def before_told():
    text = swap("_, before, _ = _status(name, TIMEOUT_S)", "_, before, first = _status(name, TIMEOUT_S)")
    old = 'diagnostics.reason("mic_setup.task_failed", exit=last_result)'
    assert text.count(old) == 1
    text = text.replace(old, 'diagnostics.reason("mic_setup.task_failed", exit=int(first))')
    old = "                if last_result:\n"
    assert text.count(old) == 1
    return text.replace(old, "                if int(first):\n")


PLANTS = {
    "the file of main": subprocess.run(
        ["git", "show", f"{MAIN}:{FILE.as_posix()}"], capture_output=True, check=True
    ).stdout.decode(),
    "LastTaskResult out of STATUS": swap("|$($info.LastTaskResult)", ""),
    "a result of 0 told too": swap(
        "                if last_result:\n                    diagnostics", "                if True:\n                    diagnostics"
    ),
    "STILL_RUNNING = -1": swap("STILL_RUNNING = 267009", "STILL_RUNNING = -1"),
    "last != before and, out": swap("last != before and ", ""),
    'state != "Running" and, out': swap('state != "Running" and ', ""),
    "-ErrorAction Stop out of Get-ScheduledTask": swap('" -ErrorAction Stop; $info', '"; $info'),
    "-ErrorAction Stop out of Get-ScheduledTaskInfo": swap(
        "Get-ScheduledTaskInfo -ErrorAction Stop;", "Get-ScheduledTaskInfo;"
    ),
    "the result read before the run is the one told": before_told(),
}


def tests():
    done = subprocess.run(
        ["uv", "run", "pytest", "-v", "-p", "no:cacheprovider", TESTS], capture_output=True, text=True
    )
    return done.returncode, done.stdout + done.stderr


wrong = 0
code, out = tests()
print(sys.platform, sys.version.split()[0], "| main is", MAIN)
print(out)
print("HEAD exit", code)
wrong += code != 0
for name, text in PLANTS.items():
    assert text != HEAD, name
    compile(text, str(FILE), "exec")
    FILE.write_bytes(text.encode())
    diff = subprocess.run(["git", "diff", "-U0", "--", str(FILE)], capture_output=True, text=True).stdout
    code, out = tests()
    FILE.write_bytes(HEAD.encode())
    failed = re.findall(r"^FAILED \S+::(.+)$", out, re.MULTILINE)
    print(f"== PLANT {name}: exit {code}, {out.strip().splitlines()[-1]}")
    if name != "the file of main":
        print("\n".join(line for line in diff.splitlines() if line[:1] in "+-" and line[:3] not in ("+++", "---")))
    print("\n".join(f"   FAILED {line[:220]}" for line in failed))
    wrong += code != 1 or not failed
code, out = tests()
print("HEAD again, exit", code, out.strip().splitlines()[-1])
wrong += code != 0
clean = subprocess.run(["git", "status", "--short", "--", "src"], capture_output=True, text=True).stdout
print("src changed after:", repr(clean))
print("PLANTS", "FAIL" if wrong or clean else "OK")
sys.exit(1 if wrong or clean else 0)
