"""Item 2: the tests of src/ritmelli/machine pass on the head and fail with each plant, one at a time."""

import re
import subprocess
import sys
from pathlib import Path

SETUP = Path("src/ritmelli/machine/mic_setup.py")
CHECK = Path("src/ritmelli/machine/mic_check.py")
HEAD = {file: file.read_bytes().decode() for file in (SETUP, CHECK)}


def swap(file, old, new):
    assert HEAD[file].count(old) == 1, (old, HEAD[file].count(old))
    return file, HEAD[file].replace(old, new)


def moved():
    rule = "    if reason := protected_folder.unprotected_reason():\n        errors ="
    lines = (
        '    begun: Record = {"at": datetime.now(UTC).isoformat(), "by_task": by_task}\n'
        '    _save_result(begun | {"ended": False})\n'
    )
    _, without = swap(SETUP, lines, "")
    assert without.count(rule) == 1
    return SETUP, without.replace(rule, lines + rule)


SILENT = 'found["silent"] if found["checked"] or found["silent"] else None'
PLANTS = {
    "begun and its save above the protected folder rule": moved(),
    "_save_result({}) first in _remove": swap(
        SETUP, "def _remove() -> None:\n", "def _remove() -> None:\n    _save_result({})\n"
    ),
    "failed.__cause__ or failed -> failed": swap(SETUP, "failed.__cause__ or failed", "failed"),
    "_outcome(None, error, len(refused)) -> _outcome(None, error)": swap(
        SETUP, "_outcome(None, error, len(refused))", "_outcome(None, error)"
    ),
    "_outcome(report)) -> _outcome(None))": swap(SETUP, "_outcome(report))", "_outcome(None))"),
    "next(iter(refused), None) -> next(reversed(refused), None)": swap(
        SETUP, "next(iter(refused), None)", "next(reversed(refused), None)"
    ),
    "None if silent is None else len(devices_of(silent)) -> len(devices_of(silent or ()))": swap(
        SETUP, "None if silent is None else len(devices_of(silent))", "len(devices_of(silent or ()))"
    ),
    '| {"opens": False} out': swap(CHECK, ' | {"opens": False}', ""),
    "WAIT_S * 2, faults -> WAIT_S * 2, []": swap(CHECK, "WAIT_S * 2, faults", "WAIT_S * 2, []"),
    'silent = found["silent"]': swap(CHECK, SILENT, 'found["silent"]'),
    'without found["checked"] or': swap(CHECK, SILENT, 'found["silent"] if found["silent"] else None'),
    'without or found["silent"]': swap(CHECK, SILENT, 'found["silent"] if found["checked"] else None'),
}


def tests():
    done = subprocess.run(
        ["uv", "run", "pytest", "-q", "-p", "no:cacheprovider", "src/ritmelli/machine"], capture_output=True, text=True
    )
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
    print("\n".join(f"   FAILED {line[:200]}" for line in failed))
    wrong += code != 1 or not failed
code, out = tests()
print("HEAD again, exit", code, out.strip().splitlines()[-1])
wrong += code != 0
clean = subprocess.run(["git", "status", "--short", "--", "src"], capture_output=True, text=True).stdout
print(len(PLANTS), "plants; src changed after:", repr(clean))
print("PLANTS", "WRONG" if wrong or clean else "OK")
sys.exit(1 if wrong or clean else 0)
