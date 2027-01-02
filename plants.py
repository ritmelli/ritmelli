"""One wrong change at a time in the storage code, and the scenarios that fail."""
import subprocess
from pathlib import Path

DISK, SAVES = "src/ritmelli/storage/disk.py", "src/ritmelli/storage/saves.py"
RUN = "src/ritmelli/storage/settings/run.py"
PLANTS = [
    ("the reads do not count", DISK, "            spent += time.perf_counter() - began\n            last =", "            last ="),
    ("the rewrites do not count", DISK, "                spent += time.perf_counter() - began\n            time.sleep", "            time.sleep"),
    ("one try more", DISK, "+ spent >= TRIES", "+ spent > TRIES"),
    ("the data of before a refused rewrite is kept", DISK, "began, data = time.perf_counter(), None", "began = time.perf_counter()"),
    ("a refused rewrite counts as whole", DISK, "                with suppress(PermissionError):\n                    _fill(temporary, latest)\n                    data = latest\n", "                data = latest\n                with suppress(PermissionError):\n                    _fill(temporary, latest)\n"),
    ("a refused rewrite fails the save", DISK, "with suppress(PermissionError):", "with suppress(KeyError):"),
    ("no swap after a rewrite that ends the second", DISK, "                spent += time.perf_counter() - began\n            time.sleep", "                spent += time.perf_counter() - began\n                if spent >= TRIES * STEP:\n                    raise TimeoutError(f\"{path.name} keeps changing\")\n            time.sleep"),
    ("the notice from the first reading", RUN, "        if unread is None:\n            now.saves.kept", "        if unread is None and not written:\n            now.saves.kept"),
    ("the notice from no reading", RUN, "        if unread is None:\n            now.saves.kept", "        if not chosen:\n            now.saves.kept"),
    ("a refused reading empties what is kept", RUN, "        if unread is None:\n            now.saves.kept", "        if True:\n            now.saves.kept"),
    ("a swap keeps what was read before", RUN, "    now.saves.kept = now.first | _taken(now.fields, written)\n", ""),
    ("a swap keeps only the choices", RUN, "_taken(now.fields, written)", "chosen"),
    ("a failed save compares the choices alone", RUN, "lambda: now.saves.kept | chosen", "lambda: now.first | chosen"),
    ("the notice decided before the tries", SAVES, "        try:\n            disk.rewrite", "        before = gets() != self.kept\n        try:\n            disk.rewrite"),
]
for name, file, old, new in PLANTS:
    path = Path(file)
    whole = path.read_text("utf-8")
    assert whole.count(old) == 1, (name, whole.count(old))
    changed = whole.replace(old, new)
    if name.startswith("the notice decided"):
        changed = changed.replace("            unsaved = gets() != self.kept\n", "            unsaved = before and gets() != self.kept or before\n")
        changed = changed.replace("            self.kept = gets()\n", "            self.kept, before = gets(), False\n")
    path.write_text(changed, "utf-8")
    try:
        done = subprocess.run(["uv", "run", "pytest", "-q", "-p", "no:cacheprovider", "src/ritmelli/storage"], capture_output=True, text=True, timeout=300)
    finally:
        path.write_text(whole, "utf-8")
    failed = [line.split("::")[1].split(" - ")[0] for line in done.stdout.splitlines() if line.startswith("FAILED")]
    print(("caught  " if failed else "SURVIVES"), name, failed)
