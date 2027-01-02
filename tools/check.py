import hashlib
import json
import re
import shlex
import subprocess
import sys
import threading
from datetime import UTC, datetime
from itertools import batched
from operator import itemgetter
from pathlib import Path
from subprocess import CompletedProcess
from typing import IO, Any, cast

if sys.platform == "win32":
    import msvcrt

STEP = re.compile(r"^ *(?:- )?run: (uv .+)$", re.MULTILINE)
CAUGHT = "elevator/caught"
PR_FILES = ("--", ".", f":(exclude){CAUGHT}")
DELETED = "0" * 40
RECORD = "elevator-caught.jsonl"
GIT_TIMEOUT = 60.0
STEP_TIMEOUT = 900.0
KILL_TIMEOUT = 60.0
FLAGGED = 1
PATTERNS = {
    "ruff format": re.compile(r" *--> (?P<file>.+):\d+:\d+$"),
    "python tools/check_layout.py": re.compile(r"(?P<file>src/[^\s:]+):"),
    "python tools/lint/run.py": re.compile(r"(?P<file>[^\s:]+):\d+: (?P<rule>[\w-]+):"),
    "lint-imports": re.compile(r"(?P<rule>.+) BROKEN$"),
    "pytest": re.compile(r"(?:FAILED |ERROR |(?=\S+ \S* Timeout))(?P<file>[^\s:]+)"),
}
LEFT = "The multi-line steps of .github/workflows/check.yml run only in the CI."
MISSING = "::error::run `uv run python tools/check.py` and commit {}"
STALE = "::error::a file changed after the last run of tools/check.py, or that run saw a new file the PR does not commit: commit or delete it, run tools/check.py again and commit the file"
BEFORE = f"::notice::the merge base has no tools/check.py: {CAUGHT}/ is checked once main is merged in"
DETACHED = f"HEAD is detached, so no branch names {CAUGHT}/<branch>.json: switch to the branch of the PR and run again"
MERGING = "a merge is open: commit it, then run tools/check.py"
CHANGED = "changed while the steps ran: {}. The steps may not have passed on the files of now: run tools/check.py again"


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, check=True, timeout=GIT_TIMEOUT
    )
    return done.stdout.decode()


def names(root: Path, *args: str) -> set[str]:
    return set(git(root, *args, *PR_FILES).split("\0")) - {""}


def fingerprint(files: dict[str, str]) -> str:
    listed = "".join(f"{path}\0{blob}\n" for path, blob in sorted(files.items()))
    return hashlib.sha256(listed.encode()).hexdigest()


def kept(branch: str) -> str:
    return f"{CAUGHT}/{branch.replace('/', '-')}.json"


def tool(step: str) -> str:
    words = step.split()
    if words[1] != "run":
        return step
    return " ".join(word for word in words[2:] if not word.startswith("-"))


def killed(child: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        tree = ["taskkill", "/T", "/F", "/PID", str(child.pid)]
        subprocess.run(tree, capture_output=True, timeout=KILL_TIMEOUT)
    child.terminate()
    try:
        child.wait(KILL_TIMEOUT)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def ran(root: Path, command: list[str]) -> CompletedProcess[bytes]:
    child = subprocess.Popen(
        command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    try:
        out = child.communicate(timeout=STEP_TIMEOUT)[0]
    except subprocess.TimeoutExpired:
        killed(child)
        raise
    return CompletedProcess(command, child.returncode, out)


def relayed(
    step: subprocess.Popen[bytes], lines: list[bytes], failed: list[Exception]
) -> None:
    try:
        for line in cast(IO[bytes], step.stdout):
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()
            lines.append(line)
    except Exception as error:
        failed.append(error)
    else:
        step.wait()


def echoed(root: Path, command: list[str]) -> CompletedProcess[bytes]:
    lines: list[bytes] = []
    failed: list[Exception] = []
    step = subprocess.Popen(
        command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    relay = threading.Thread(target=relayed, args=(step, lines, failed), daemon=True)
    relay.start()
    relay.join(STEP_TIMEOUT)
    if step.returncode is None:
        killed(step)
        raise failed[0] if failed else subprocess.TimeoutExpired(command, STEP_TIMEOUT)
    return CompletedProcess(command, step.returncode, b"".join(lines))


def report(root: Path, step: str, flags: str) -> Any:
    command = [*shlex.split(step), *flags.split()]
    done = ran(root, command)
    return json.loads(done.stdout) if done.returncode == FLAGGED else None


def relative(root: Path, file: str) -> str:
    path = Path(file)
    if path.is_absolute():
        return path.relative_to(root).as_posix()
    return file.replace("\\", "/")


def caught(root: Path, step: str, output: str) -> list[tuple[str, str, str]]:
    name = tool(step)
    found: list[tuple[str, str]] = []
    if name == "ruff check" and (rows := report(root, step, "--output-format json")):
        found = [(row["code"], row["filename"]) for row in rows]
    elif name == "pyright" and (reported := report(root, step, "--outputjson")):
        rows = reported["generalDiagnostics"]
        failing = [row for row in rows if row["severity"] != "information"]
        found = [(row.get("rule", step), row["file"]) for row in failing]
    elif name in PATTERNS:
        lines = map(PATTERNS[name].match, output.splitlines())
        fields = [line.groupdict() for line in lines if line]
        found = [(f.get("rule", step), f.get("file", "")) for f in fields]
    return [(name, r, relative(root, f)) for r, f in found] or [(name, step, "")]


def noted(
    common: Path, branch: str, digest: str, found: list[tuple[str, str, str]]
) -> None:
    now = datetime.now(UTC).isoformat(timespec="seconds")
    stamp = {"branch": branch, "fingerprint": digest, "time": now}
    rows = [stamp | {"file": f, "rule": r, "tool": n} for n, r, f in found] or [stamp]
    with (common / RECORD).open("ab") as record:
        if sys.platform == "win32":
            record.seek(1 << 40)
            msvcrt.locking(record.fileno(), msvcrt.LK_LOCK, 1)
        record.write("".join(f"{json.dumps(row)}\n" for row in rows).encode())


def worktree(root: Path) -> dict[str, str]:
    fork = git(root, "merge-base", "origin/main", "HEAD").strip()
    changed = names(root, "diff", "-z", "--name-only", "--no-renames", fork)
    changed |= names(root, "ls-files", "-z", "--others", "--exclude-standard")
    present = [path for path in changed if (root / path).is_file()]
    blobs = iter(git(root, "hash-object", "--", *present).split())
    return dict.fromkeys(changed, DELETED) | {path: next(blobs) for path in present}


def written(path: Path, common: Path, branch: str, digest: str) -> str:
    held: list[dict[str, str]] = (
        json.loads(path.read_text("utf-8"))["caught"] if path.exists() else []
    )
    record = common / RECORD
    lines = record.read_text("utf-8").splitlines() if record.exists() else []
    mine = [row for row in map(json.loads, lines) if row.pop("branch") == branch]
    passed: set[str] = set()
    recorded: list[dict[str, str]] = []
    dropped: list[dict[str, str]] = []
    for row in reversed(mine):
        tree = row.pop("fingerprint", "")
        if "tool" not in row:
            passed.add(tree)
        elif tree not in passed:
            recorded.append(row)
        else:
            dropped.append(row)
    first: dict[tuple[str, str, str], dict[str, str]] = {}
    for row in [*(r for r in held if r not in dropped), *reversed(recorded)]:
        key = (row["tool"], row["rule"], row["file"])
        first[key] = min(first.get(key, row), row, key=itemgetter("time"))
    rows = ",".join(f"\n    {json.dumps(r, sort_keys=True)}" for r in first.values())
    return f'{{\n  "caught": [{rows}\n  ],\n  "fingerprint": "{digest}"\n}}\n'


def main(root: Path) -> int:
    merge_head = git(root, "rev-parse", "--git-path", "MERGE_HEAD").strip()
    if (root / merge_head).is_file():
        print(MERGING)
        return 1
    branch = git(root, "branch", "--show-current").strip()
    if not branch:
        print(DETACHED)
        return 1
    common = root / git(root, "rev-parse", "--git-common-dir").strip()
    files = worktree(root)
    digest = fingerprint(files)
    failed = False
    for step in STEP.findall((root / ".github/workflows/check.yml").read_text("utf-8")):
        print(f"$ {step}", flush=True)
        done = echoed(root, shlex.split(step))
        if done.returncode:
            failed = True
            output = done.stdout.decode("utf-8", "replace")
            ran_on = digest if fingerprint(worktree(root)) == digest else ""
            noted(common, branch, ran_on, caught(root, step, output))
    print(LEFT)
    if failed:
        return 1
    if changed := {path for path, _ in files.items() ^ worktree(root).items()}:
        print(CHANGED.format(", ".join(sorted(changed))))
        return 1
    noted(common, branch, digest, [])
    path = root / kept(branch)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(written(path, common, branch, digest), "utf-8", newline="\n")
    return 0


def between(root: Path, fork: str, head: str) -> dict[str, str]:
    diff = ["diff", "--raw", "-z", "--no-abbrev", "--no-renames", fork, head]
    raw = git(root, *diff, *PR_FILES).split("\0")[:-1]
    return {path: meta.split()[3] for meta, path in batched(raw, 2)}


def verify(root: Path, base: str, head: str, branch: str) -> int:
    fork = git(root, "merge-base", base, head).strip()
    if not git(root, "ls-tree", "--name-only", fork, "--", "tools/check.py"):
        print(BEFORE)
        return 0
    shown = ran(root, ["git", "show", f"{head}:{kept(branch)}"])
    if shown.returncode:
        print(MISSING.format(kept(branch)))
        return 1
    forks = (fork, git(root, "merge-base", "origin/main", head).strip())
    prints = {fingerprint(between(root, start, head)) for start in forks}
    if json.loads(shown.stdout)["fingerprint"] not in prints:
        print(STALE)
        return 1
    return 0


if __name__ == "__main__":
    here = Path.cwd().resolve()
    verifying = sys.argv[1:2] == ["--verify"]
    sys.exit(verify(here, *sys.argv[2:]) if verifying else main(here))
