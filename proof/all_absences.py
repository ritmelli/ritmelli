"""Runs every absence of the card on the head and on the base and holds each line of item 2."""
import hashlib
import json
import platform
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

here = Path(__file__).parent
FIVE = (2, 4, 7, 9.5, 12)
cases = [(mode, names, s) for mode in ("half", "none", "moved") for names in ("steady", "away") for s in FIVE]
cases += [("two", "steady", 6), ("two", "away", 12), ("zero", "steady", 4), ("other", "steady", 6), ("other", "steady", 9)]
cases += [("alike", "steady", 6), ("to-second", "steady", 7), ("windows-after", "steady", 4), ("refused", "steady", 4)]


def one(job):
    done = subprocess.run([sys.executable, str(here / "one_absence.py"), *map(str, job)], capture_output=True, text=True, timeout=90)
    if done.returncode:
        return {"job": job, "failed": done.stderr[-1500:]}
    return json.loads(done.stdout.splitlines()[-1])


run_head = here.parent / "src/ritmelli/ports/win_volume/run.py"


def blob(path):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


import importlib.util

print(platform.platform(), "python", platform.python_version(), "comtypes", importlib.util.find_spec("comtypes") and __import__("importlib.metadata").metadata.version("comtypes"))
print("run.py head", blob(run_head), "base", blob(here / "base_run.py"))
jobs = [(tree, *case) for case in cases for tree in ("base", "head")]
with ThreadPoolExecutor(16) as pool:
    rows = list(pool.map(one, jobs))
broken = [r for r in rows if "failed" in r]
for r in broken:
    print("BROKEN", r["job"], r["failed"])
if broken:
    sys.exit(3)
by = {(r["tree"], r["mode"], r["names"], r["s"]): r for r in rows}
for r in rows:
    print("{tree:4} {mode:13} {names:6} {s:4}: app {app} windows {windows} {together:8} writes first {writes_first} tries {tries_first} second {writes_second} posted {posted} lists {lists_away}+{lists_back} alive {alive} {before}".format(
        together="APART" if r["apart"] else "together", before=r["before_return"] or "", **r))


def pick(tree, mode):
    return [r for r in rows if r["tree"] == tree and r["mode"] == mode]


def same(a, b):
    keys = ("app", "windows", "writes_first", "tries_first", "writes_second", "posted", "alive")
    return all(a[k] == b[k] for k in keys)


held = {}
for names in ("steady", "away"):
    for tree in ("base", "head"):
        got = [r["apart"] for r in pick(tree, "half") if r["names"] == names]
        print(f"half {names}: {tree} apart in {sum(got)} of {len(got)}")
        held[f"half {names} {tree}"] = len(got) == 5 and sum(got) == (5 if tree == "base" else 0)
held["half: head writes 0.75 once"] = all(r["writes_first"] == [0.75] and r["tries_first"] == 1 for r in pick("head", "half"))
for mode in ("none", "moved"):
    held[f"{mode}: head and base equal, no write, app has the level of Windows"] = all(
        same(a, b) and not a["tries_first"] and not a["apart"] for a, b in zip(pick("head", mode), pick("base", mode), strict=True))
held["two: head writes only 0.25, once"] = all(r["writes_first"] == [0.25] and not r["apart"] for r in pick("head", "two"))
held["zero: head writes 0.0 once"] = all(r["writes_first"] == [0.0] and not r["apart"] for r in pick("head", "zero"))
held["other: head writes nothing to either"] = all(
    not r["tries_first"] and not r["writes_second"] and not r["apart"] and r["before_return"]["app"] == r["before_return"]["second"] for r in pick("head", "other"))
held["alike: head writes nothing and shows the level of Windows"] = all(
    not r["tries_first"] and not r["writes_second"] and not r["apart"] and r["before_return"]["app"] == 0.5 for r in pick("head", "alike"))
held["to-second: a level set on the new mic goes only to it"] = all(r["writes_second"] == [0.25] and not r["tries_first"] for r in pick("head", "to-second"))
held["windows-after: the level of Windows wins"] = all(r["app"] == r["windows"] == 0.3125 and r["writes_first"] == [0.75] for r in pick("head", "windows-after"))
held["refused: one try and no other"] = all(r["tries_first"] == 1 and not r["writes_first"] for r in pick("head", "refused"))
held["lists asked while away: head and base within one lap"] = all(
    abs(by["head", *c]["lists_away"] - by["base", *c]["lists_away"]) <= 1 for c in cases)
held["no pointer outlives the thread"] = all(not r["alive"] for r in rows)
for what, ok in held.items():
    print("ok  " if ok else "FAIL", what)
sys.exit(not all(held.values()))
