import subprocess
import sys
from pathlib import Path

from check import PR_FILES, git

DELETED = "deleted file mode "
CONFLICT = "remerge CONFLICT "
HEADERS = ("remerge ", "index ", "--- ", "+++ ", DELETED)
WHOLE_FILE = f"{CONFLICT}(modify/delete): "
ALIGNMENTS = ("--indent-heuristic", "--no-indent-heuristic")


def resolves_aligned(commit: str, alignment: str) -> bool:
    remerge = ("--remerge-diff", alignment, "--format=", "-U0")
    shown = git(Path(), "show", *remerge, commit, *PR_FILES)
    files = shown.split("diff --git ")
    if any(f"\n{DELETED}" in file and f"\n{CONFLICT}" not in file for file in files):
        return False
    hunk = inside = replaced = False
    for line in shown.splitlines():
        if line.startswith(("diff --git ", "@@ ")):
            hunk, replaced = line.startswith("@@ "), False
            inside = inside and hunk
        elif not hunk:
            if not (inside or line.startswith(HEADERS)):
                return False
            inside = inside or line.startswith(WHOLE_FILE)
        elif line.startswith("-"):
            inside = inside or line.startswith("-<<<<<<<")
            if not inside:
                return False
            inside, replaced = not line.startswith("->>>>>>>"), True
        elif not (inside or replaced):
            return False
    return True


def only_resolves(commit: str) -> bool:
    return any(resolves_aligned(commit, alignment) for alignment in ALIGNMENTS)


def own_change(base: str, head: str) -> str:
    try:
        rows = git(Path(), "rev-list", "--parents", head, f"^{base}").splitlines()
        listed = [line.split() for line in rows]
        graph = {commit: parents for commit, *parents in listed}
        commit = listed[0][0] if listed else head
        while commit in graph:
            mine = [parent for parent in graph[commit] if parent in graph]
            if len(mine) != 1 or not only_resolves(commit):
                return commit
            commit = mine[0]
    except subprocess.CalledProcessError:
        return head
    return commit


if __name__ == "__main__":
    for each in sys.stdin.read().split():
        print(own_change(sys.argv[1], each))
