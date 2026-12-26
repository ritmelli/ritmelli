"""Item 7: the three test paths of the card pass on the head and fail with each plant, one at a time."""

import re
import subprocess
import sys
from pathlib import Path

SRC = Path("src/ritmelli")
STATE, CLIENT, DOWNLOAD = SRC / "update/run_state.py", SRC / "update/client.py", SRC / "update/download.py"
TRACE, APP = SRC / "diagnostics/trace.py", SRC / "app.py"
HEAD = {file: file.read_bytes().decode() for file in (STATE, CLIENT, DOWNLOAD, TRACE, APP)}
TESTS = "src/ritmelli/update", "src/ritmelli/diagnostics", "src/ritmelli/app_modes_test.py"


def swap(file, number, old, new):
    lines = HEAD[file].splitlines(keepends=True)
    assert lines[number - 1].count(old) == 1, (file, number, old, lines[number - 1])
    lines[number - 1] = lines[number - 1].replace(old, new)
    return file, "".join(lines)


NEAREST = "(*reversed(causes), error)"
PLANTS = {
    "fault out of the keys a write drops": swap(STATE, 37, '("erro", "fault")', '("erro",)'),
    "OSError in the suppress of _fault": swap(CLIENT, 72, "contextlib.suppress(Exception)", "contextlib.suppress(OSError)"),
    "str(error) as one more field": swap(
        CLIENT, 73, "diagnostics.described(error, where)", 'diagnostics.described(error, where) | {"text": str(error)}'
    ),
    "from None": swap(DOWNLOAD, 83, "from cause", "from None"),
    "OSError in the isinstance": swap(DOWNLOAD, 82, "isinstance(reason, Exception)", "isinstance(reason, OSError)"),
    "only the numbers of the error itself": swap(TRACE, 61, NEAREST, "(error,)"),
    "a cause wins over the error itself": swap(TRACE, 61, NEAREST, "(error, *reversed(causes))"),
    "except OSError in app.py": swap(APP, 110, "except Exception as error", "except OSError as error"),
    "no write of the state": swap(APP, 111, "run_state.write(folder, client.failure(error))", "pass"),
    "return 1 in place of raise": swap(APP, 112, "raise", "return 1"),
}


def tests():
    done = subprocess.run(["uv", "run", "pytest", "-p", "no:cacheprovider", *TESTS], capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


wrong = 0
code, out = tests()
print("HEAD exit", code, out.strip().splitlines()[-1])
wrong += code != 0
for name, (file, text) in PLANTS.items():
    assert text != HEAD[file], name
    compile(text, str(file), "exec")
    file.write_bytes(text.encode())
    diff = subprocess.run(["git", "diff", "-U0", "--", str(file)], capture_output=True, text=True).stdout
    code, out = tests()
    file.write_bytes(HEAD[file].encode())
    failed = re.findall(r"^FAILED \S+::(.+)$", out, re.MULTILINE)
    print(f"== PLANT {name}: exit {code}, {out.strip().splitlines()[-1]}")
    print("\n".join(line for line in diff.splitlines() if line[:1] in "+-" and line[:3] not in ("+++", "---")))
    print("\n".join(f"   FAILED {line[:220]}" for line in failed))
    wrong += code != 1 or not failed or "Timeout" in out
code, out = tests()
print("HEAD again, exit", code, out.strip().splitlines()[-1])
wrong += code != 0
clean = subprocess.run(["git", "status", "--short", "--", "src"], capture_output=True, text=True).stdout
print(len(PLANTS), "plants; src changed after:", repr(clean))
print("PLANTS", "WRONG" if wrong or clean else "OK")
sys.exit(1 if wrong or clean else 0)
